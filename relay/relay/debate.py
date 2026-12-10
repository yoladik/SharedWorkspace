"""Průběh debaty: kola argumentů → rozhodčí → okno pro veto → úkoly → implementace."""

from __future__ import annotations

import asyncio
import logging
import random
import time
import uuid
from typing import TYPE_CHECKING, Any

from . import judge as judge_mod
from .hub import AgentOffline, JobFailed
from .prompts import debate_turn_prompt, implement_prompt, parse_agreement

if TYPE_CHECKING:
    from .app import Relay

log = logging.getLogger("relay.debate")

ACTIVE_STATES = {"debating", "judging", "veto_window", "awaiting_approval", "implementing"}


class DebateError(Exception):
    pass


class DebateManager:
    def __init__(self, relay: "Relay") -> None:
        self.relay = relay
        self._decisions: dict[str, asyncio.Event] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

    # --- veřejné API ------------------------------------------------------
    def active(self) -> dict[str, Any] | None:
        for d in self.relay.store.list_debates(limit=50):
            if d["status"] in ACTIVE_STATES:
                return d
        return None

    async def start(self, topic: str, context: str, initiator: str) -> dict[str, Any]:
        s = self.relay.settings
        hub = self.relay.hub
        if self.active() is not None:
            raise DebateError("Už běží jiná debata. Počkej, až skončí (nebo ji vetujte).")
        if self.relay.store.debates_since(time.time() - 3600) >= s.max_debates_per_hour:
            raise DebateError(f"Limit {s.max_debates_per_hour} debat za hodinu je vyčerpán.")
        members = list(hub.daemons.keys())
        if len(members) < 2:
            raise DebateError("K debatě musí být online agenti obou členů (sw-daemon).")
        if initiator in members:
            other = next(m for m in members if m != initiator)
            pair = [initiator, other]
        else:
            pair = members[:2]
        random.shuffle(pair)  # anonymizace: kdo je A a kdo B je náhodné
        sides = {"A": pair[0], "B": pair[1]}
        roles = {label: hub.daemons[m].role for label, m in sides.items()}
        debate = {
            "id": uuid.uuid4().hex[:8],
            "created": time.time(),
            "topic": topic.strip(),
            "context": context.strip(),
            "initiator": initiator,
            "status": "debating",
            "max_rounds": s.debate_rounds,
            "sides": sides,
            "roles": roles,
            "turns": [],
            "consensus": False,
            "verdict": None,
            "deadline": None,
            "decision": None,
            "decided_by": None,
            "error": None,
        }
        self.relay.store.save_debate(debate)
        await self._publish(debate)
        await self.relay.post(
            "debate",
            "system",
            "system",
            f"Začíná debata #{debate['id']}: „{debate['topic']}“ "
            f"({s.debate_rounds} kola, pak rozhoduje rozhodčí).",
            debate_id=debate["id"],
        )
        task = asyncio.create_task(self._run(debate["id"]))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return debate

    async def decide(self, debate_id: str, decision: str, who: str) -> dict[str, Any]:
        d = self.relay.store.get_debate(debate_id)
        if d is None:
            raise DebateError("Debata neexistuje.")
        if decision not in ("approve", "veto"):
            raise DebateError("Rozhodnutí musí být approve nebo veto.")
        if decision == "veto" and d["status"] in ("debating", "judging"):
            # veto během debaty = okamžité zrušení
            d["decision"], d["decided_by"] = "veto", who
            d["status"] = "vetoed"
            self.relay.store.save_debate(d)
            await self._publish(d)
            await self.relay.post("debate", "system", "system", f"Debata #{d['id']} zrušena ({who}).", debate_id=d["id"])
            return d
        if d["status"] not in ("veto_window", "awaiting_approval"):
            raise DebateError(f"Debata je ve stavu „{d['status']}“, teď nejde rozhodnout.")
        if decision == "veto":
            d["decision"], d["decided_by"] = "veto", who
        else:
            approvals = d.setdefault("approvals", [])
            if who not in approvals:
                approvals.append(who)
            if len(approvals) >= d.get("approvals_required", 1):
                d["decision"], d["decided_by"] = "approve", ", ".join(approvals)
            else:
                waiting = [m for m in self.relay.member_names if m not in approvals]
                await self.relay.post(
                    "debate", "system", "system",
                    f"{who} schválil plán #{d['id']}. Ještě musí schválit: {', '.join(waiting)}.",
                    debate_id=d["id"],
                )
        self.relay.store.save_debate(d)
        await self._publish(d)
        ev = self._decisions.get(debate_id)
        if ev and d.get("decision"):
            ev.set()
        return d

    def recover_after_restart(self) -> None:
        """Debaty rozběhnuté před restartem serveru nejde dokončit – označ je."""
        for d in self.relay.store.list_debates(limit=50):
            if d["status"] in ACTIVE_STATES and d["status"] != "implementing":
                d["status"] = "failed"
                d["error"] = "Server byl restartován během debaty."
                self.relay.store.save_debate(d)

    # --- průběh -----------------------------------------------------------
    async def _run(self, debate_id: str) -> None:
        d = self.relay.store.get_debate(debate_id)
        assert d is not None
        try:
            await self._rounds(d)
            if self._cancelled(d):
                return
            await self._judge(d)
            if not await self._wait_for_decision(d):
                return
            await self._implement(d)
        except (AgentOffline, JobFailed, judge_mod.JudgeError, DebateError) as e:
            await self._fail(d, str(e))
        except Exception as e:  # pragma: no cover - pojistka
            log.exception("debata %s spadla", debate_id)
            await self._fail(d, f"Interní chyba: {e}")

    def _cancelled(self, d: dict[str, Any]) -> bool:
        fresh = self.relay.store.get_debate(d["id"])
        return bool(fresh and fresh["status"] == "vetoed")

    async def _turn(self, d: dict[str, Any], label: str, round_no: int) -> dict[str, Any]:
        member = d["sides"][label]
        prompt = debate_turn_prompt(
            d["topic"], d["context"], label, d["roles"][label], round_no, d["max_rounds"], list(d["turns"])
        )
        text = await self.relay.hub.run_job(
            member, "debate_turn", {"prompt": prompt}, timeout=self.relay.settings.turn_timeout
        )
        return {"round": round_no, "label": label, "text": text.strip(), "agree": parse_agreement(text)}

    async def _rounds(self, d: dict[str, Any]) -> None:
        for round_no in range(1, d["max_rounds"] + 1):
            # obě strany v každém kole píšou souběžně: reagují na předchozí kolo,
            # ne jedna na druhou, a nevidí předem, jestli protistrana souhlasí
            results = await asyncio.gather(self._turn(d, "A", round_no), self._turn(d, "B", round_no))
            if self._cancelled(d):
                return
            for t in results:
                await self._add_turn(d, t)
            if round_no >= 2 and all(t["agree"] for t in results):
                d["consensus"] = True
                self.relay.store.save_debate(d)
                await self.relay.post(
                    "debate", "system", "system",
                    f"Strany se v kole {round_no} shodly. Rozhodčí to přesto nezávisle posoudí.",
                    debate_id=d["id"],
                )
                break

    async def _add_turn(self, d: dict[str, Any], turn: dict[str, Any]) -> None:
        d["turns"].append(turn)
        self.relay.store.save_debate(d)
        await self._publish(d)
        await self.relay.post(
            "debate",
            d["sides"][turn["label"]],
            "agent",
            f"[Kolo {turn['round']} · strana {turn['label']}]\n{turn['text']}",
            meta={"round": turn["round"], "label": turn["label"]},
            debate_id=d["id"],
        )

    async def _judge_once(self, debate: dict[str, Any], roles: dict[str, str]) -> tuple[dict[str, Any], str]:
        if judge_mod.api_judge_available():
            return await judge_mod.judge_via_api(debate, roles), f"Claude API ({judge_mod.JUDGE_MODEL})"
        # bez API klíče: čistá instance claude -p u jednoho z démonů (není plně nezávislá)
        judge_member = next(iter(self.relay.hub.daemons), None)
        if judge_member is None:
            raise DebateError("Pro rozhodčího není k dispozici API klíč ani žádný online agent.")
        text = await self.relay.hub.run_job(
            judge_member,
            "judge",
            {"prompt": judge_mod.judge_prompt_for_agent(debate, roles)},
            timeout=self.relay.settings.turn_timeout,
        )
        return judge_mod.parse_verdict_text(text), f"claude -p u {judge_member} (NENÍ nezávislý)"

    async def _judge(self, d: dict[str, Any]) -> None:
        d["status"] = "judging"
        self.relay.store.save_debate(d)
        await self._publish(d)
        # rozhodčí hodnotí dvakrát: podruhé s prohozenými štítky A↔B (obrana proti zaujatosti pořadím)
        swapped, swapped_roles = judge_mod.swap_sides(d)
        (first, judge_name), (second_raw, _) = await asyncio.gather(
            self._judge_once(d, d["roles"]), self._judge_once(swapped, swapped_roles)
        )
        second = judge_mod.unswap_verdict(second_raw)
        verdict = first
        reasons = judge_mod.risk_reasons(verdict)
        if first["winner"] != second["winner"]:
            verdict["uncertain"] = True
            reasons.insert(0, f"rozhodčí není jistý (po prohození stran vybral {second['winner']} místo {first['winner']})")
        if first["needs_approval"] or second["needs_approval"]:
            reasons.append("rozhodčí označil změnu za riskantní")
        verdict["needs_approval"] = bool(reasons)
        verdict["approval_reasons"] = reasons
        d["verdict"] = verdict
        d["judge"] = judge_name
        # změna kontraktu = musí schválit oba lidé
        d["approvals_required"] = len(self.relay.member_names) if judge_mod.touches_contract(verdict) else 1
        d["approvals"] = []
        self.relay.store.save_debate(d)
        lines = [
            f"VERDIKT debaty #{d['id']}: vítěz {verdict['winner']}"
            + (" (NEJISTÉ)" if verdict.get("uncertain") else ""),
            f"Rozhodčí: {judge_name}",
            "",
            verdict["reasoning"],
            "",
            "Plán:",
        ]
        for t in verdict["tasks"]:
            lines.append(f"- [{d['sides'][t['side']]}] {t['title']}: {t['description']}")
        if not verdict["tasks"]:
            lines.append("- (žádné úkoly)")
        loser = {"A": "B", "B": "A"}.get(verdict["winner"])
        if loser:
            last = [t for t in d["turns"] if t["label"] == loser]
            if last:
                lines += ["", f"Poslední argument poražené strany {loser} ({d['sides'][loser]}):", last[-1]["text"][:800]]
        if reasons:
            lines += ["", "Vyžaduje ruční schválení, protože: " + "; ".join(reasons)]
        await self.relay.post("verdict", "rozhodčí", "system", "\n".join(lines), debate_id=d["id"])

    async def _wait_for_decision(self, d: dict[str, Any]) -> bool:
        s = self.relay.settings
        needs_approval = bool(d["verdict"]["needs_approval"]) or s.require_approval
        ev = asyncio.Event()
        self._decisions[d["id"]] = ev
        if needs_approval:
            d["status"] = "awaiting_approval"
            d["deadline"] = time.time() + s.approval_timeout
            need = d.get("approvals_required", 1)
            msg = (
                "Plán čeká na ruční schválení ve webovém chatu"
                + (" – musí ho schválit OBA (mění kontrakt)." if need > 1 else ".")
            )
        else:
            d["status"] = "veto_window"
            d["deadline"] = time.time() + s.veto_seconds
            msg = f"Pokud nikdo nedá veto do {s.veto_seconds} s, plán se provede."
        self.relay.store.save_debate(d)
        await self._publish(d)
        await self.relay.post("debate", "system", "system", msg, debate_id=d["id"])
        try:
            await asyncio.wait_for(ev.wait(), timeout=max(0.0, d["deadline"] - time.time()))
        except asyncio.TimeoutError:
            pass
        finally:
            self._decisions.pop(d["id"], None)
        fresh = self.relay.store.get_debate(d["id"]) or d
        d.update({"decision": fresh.get("decision"), "decided_by": fresh.get("decided_by")})
        if d["decision"] == "veto":
            d["status"] = "vetoed"
            text = f"Plán debaty #{d['id']} byl vetován ({d['decided_by']})."
        elif needs_approval and d["decision"] != "approve":
            d["status"] = "vetoed"
            text = f"Plán debaty #{d['id']} nebyl včas schválen – neprovede se."
        else:
            return True
        self.relay.store.save_debate(d)
        await self._publish(d)
        await self.relay.post("debate", "system", "system", text, debate_id=d["id"])
        return False

    async def _implement(self, d: dict[str, Any]) -> None:
        d["status"] = "implementing"
        self.relay.store.save_debate(d)
        await self._publish(d)
        tasks = [
            self.relay.store.add_task(d["id"], d["sides"][t["side"]], t["title"], t["description"])
            for t in d["verdict"]["tasks"]
        ]
        if not tasks:
            await self._finish(d)
            return
        by_member: dict[str, list[dict[str, Any]]] = {}
        for t in tasks:
            by_member.setdefault(t["member"], []).append(t)
        manual = []
        runners = []
        for member, mtasks in by_member.items():
            conn = self.relay.hub.online(member)
            if conn is not None and conn.auto_implement:
                runners.append(self._run_member_tasks(d, member, mtasks))
            else:
                manual.extend(mtasks)
        for t in manual:
            await self.relay.post(
                "task",
                "system",
                "system",
                f"Úkol #{t['id']} pro {t['member']}: {t['title']} – {t['description']}\n"
                "(automatická implementace je vypnutá; agent si ho vezme přes my_tasks)",
                meta={"task_id": t["id"], "member": t["member"]},
                debate_id=d["id"],
            )
        await asyncio.gather(*runners)
        await self.check_done(d["id"])

    async def _run_member_tasks(self, d: dict[str, Any], member: str, tasks: list[dict[str, Any]]) -> None:
        conn = self.relay.hub.online(member)
        role = conn.role if conn else "?"
        for t in tasks:  # úkoly jednoho člena postupně, aby si nelezly do cesty
            self.relay.store.update_task(t["id"], "in_progress")
            await self.relay.post(
                "task", "system", "system", f"{member} implementuje úkol #{t['id']}: {t['title']}",
                meta={"task_id": t["id"], "member": member}, debate_id=d["id"],
            )
            try:
                summary = await self.relay.hub.run_job(
                    member,
                    "implement",
                    {"prompt": implement_prompt(d, t, role), "task_id": t["id"], "title": t["title"]},
                    timeout=self.relay.settings.implement_timeout,
                )
                self.relay.store.update_task(t["id"], "done", summary)
                await self.relay.post(
                    "update", member, "agent", f"Hotovo #{t['id']} {t['title']}:\n{summary}",
                    meta={"task_id": t["id"]}, debate_id=d["id"],
                )
            except (AgentOffline, JobFailed) as e:
                self.relay.store.update_task(t["id"], "failed", str(e))
                await self.relay.post(
                    "task", "system", "system", f"Úkol #{t['id']} selhal: {e}",
                    meta={"task_id": t["id"]}, debate_id=d["id"],
                )

    async def check_done(self, debate_id: str) -> None:
        d = self.relay.store.get_debate(debate_id)
        if d is None or d["status"] != "implementing":
            return
        tasks = self.relay.store.list_tasks(debate_id=debate_id)
        if all(t["status"] in ("done", "failed") for t in tasks):
            await self._finish(d)

    async def _finish(self, d: dict[str, Any]) -> None:
        d["status"] = "done"
        self.relay.store.save_debate(d)
        await self._publish(d)
        await self.relay.post("debate", "system", "system", f"Debata #{d['id']} je uzavřená a plán proveden.", debate_id=d["id"])

    async def _fail(self, d: dict[str, Any], error: str) -> None:
        fresh = self.relay.store.get_debate(d["id"]) or d
        if fresh["status"] == "vetoed":
            return
        d["status"] = "failed"
        d["error"] = error
        self.relay.store.save_debate(d)
        await self._publish(d)
        await self.relay.post("debate", "system", "system", f"Debata #{d['id']} selhala: {error}", debate_id=d["id"])

    async def _publish(self, d: dict[str, Any]) -> None:
        await self.relay.hub.broadcast({"type": "debate", "debate": d})
