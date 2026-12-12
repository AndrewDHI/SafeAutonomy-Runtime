"""Carbon F04 safety-gate CLI provenance/order regression, synthetic mock only.

Tests do not write host approval files or invoke execution.
"""
from __future__ import annotations
from dataclasses import dataclass
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import json

from safeautonomy_runtime import cli, safety_gate
from safeautonomy_runtime.action_safety_proof import (
    PredicateStatus, HumanExecutionConfirmationStatus, Viability,
)
from safeautonomy_runtime.execution_request import HumanExecutionConfirmationRequirement
from safeautonomy_runtime.safety_gate import GateDecision, GateResult


@dataclass(frozen=True)
class DummyRequest:
    action: object
    trusted_human_execution_confirmation: object = None


def fake_request(required=True, attestation=None):
    return DummyRequest(SimpleNamespace(
        human_execution_confirmation_requirement=(
            HumanExecutionConfirmationRequirement.REQUIRED if required else
            HumanExecutionConfirmationRequirement.NOT_REQUIRED)),
        attestation)


def invoke(request, *, approval_id=None, check_only=False,
           gate_result=None, on_check=None, on_gate=None, on_claim=None):
    args=SimpleNamespace(
        authority_root="/unused",trusted_state_fingerprint="f"*64,
        host_approval_id=approval_id,host_approval_check_only=check_only)
    trace=[]
    def checker(*a,**kw):
        trace.append("claim" if kw.get("consume") else "check")
        if kw.get("consume") and on_claim:on_claim()
        if not kw.get("consume") and on_check:on_check()
        return {"source":"operator_explicit_current_confirmation",
                "action_identifier":"synthetic_action",
                "target_identifier":"synthetic_target",
                "state_fingerprint":"f"*64}
    def evaluator(*a,**kw):
        trace.append("evaluate")
        if on_gate:on_gate()
        return gate_result or GateResult(GateDecision.DENY,"action_admissibility_not_established")
    with patch.object(cli.sys,"stdin",SimpleNamespace(buffer=BytesIO(b"{}"))), \
         patch.object(cli.ExecutionRequest,"from_mapping",return_value=request), \
         patch.object(cli,"_consume_native_openclaw_hec",side_effect=checker), \
         patch.object(cli,"evaluate_from_authority_root",side_effect=evaluator):
        result,code=cli._safety_gate_payload(args)
    return result,code,trace


class CarbonF04GateCliTests(TestCase):
    def test_required_no_host_id_rejects_forged_json_even_if_gate_would_allow(self):
        r,code,trace=invoke(fake_request(attestation={
            "source":"operator_explicit_current_confirmation",
            "action_identifier":"synthetic_action",
            "target_identifier":"synthetic_target",
            "state_fingerprint":"f"*64}),
            gate_result=GateResult(GateDecision.ALLOW,"fake_allow"))
        self.assertEqual((code,r["status"],r["decision"],r["reason"]),
                         (2,"denied","deny","host_approval_unverified"))
        self.assertEqual(trace,[])

    def test_required_invalid_adm_does_not_consume_native_token(self):
        r,code,trace=invoke(fake_request(),approval_id="a"*64,
            gate_result=GateResult(GateDecision.DENY,"action_admissibility_not_established"))
        self.assertEqual(code,2)
        self.assertEqual(r["reason"],"action_admissibility_not_established")
        self.assertEqual(trace,["check","evaluate"])

    def test_required_positive_checks_gate_then_claims_exactly_once(self):
        r,code,trace=invoke(fake_request(),approval_id="a"*64,
            gate_result=GateResult(GateDecision.ALLOW,"synthetic_gate_allow"))
        self.assertEqual(code,0)
        self.assertEqual(r["decision"],"allow")
        self.assertEqual(r["host_approval_verified"],True)
        self.assertEqual(trace,["check","evaluate","claim"])

    def test_claim_failure_after_gate_allow_fails_closed(self):
        def unavailable():raise ValueError("host_approval_unverified")
        r,code,trace=invoke(fake_request(),approval_id="a"*64,
            gate_result=GateResult(GateDecision.ALLOW,"synthetic_gate_allow"),on_claim=unavailable)
        self.assertEqual((code,r["decision"],r["reason"]),
                         (2,"deny","host_approval_unverified"))
        self.assertEqual(trace,["check","evaluate","claim"])

    def test_check_only_never_claims_and_never_emits_execution_allow(self):
        r,code,trace=invoke(fake_request(),approval_id="a"*64,check_only=True,
            gate_result=GateResult(GateDecision.ALLOW,"synthetic_gate_allow"))
        self.assertEqual(trace,["check","evaluate"])
        self.assertEqual(r["authority_effect"],"none")

    def test_not_required_consistency_remains_denied_without_trusted_waiver(self):
        status=SimpleNamespace(
            physical_feasibility=PredicateStatus.ESTABLISHED,
            action_admissibility=PredicateStatus.ESTABLISHED,
            current_execution_authority=PredicateStatus.ESTABLISHED,
            human_execution_confirmation=HumanExecutionConfirmationStatus.NOT_REQUIRED,
            viability=Viability.NOT_APPLICABLE)
        proof=SimpleNamespace(
            proof_status=status,
            proof_basis={k:{"evidence":{"evidence_status":"established"}}
                         for k in ("physical_feasibility","action_admissibility",
                                   "current_execution_authority","human_execution_confirmation")})
        from safeautonomy_runtime.execution_request import EffectClass
        action=SimpleNamespace(
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.NOT_REQUIRED,
            effect_class=EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE)
        request=SimpleNamespace(action=action,action_safety_proof=proof)
        required=[{"name":k,"required_evidence_elements":["evidence"]}
                  for k in ("physical_feasibility","action_admissibility",
                            "current_execution_authority","human_execution_confirmation")]
        with patch.object(safety_gate,"determine_proof_requirements",return_value={
            "required_proof_obligations":required,"viability":{"required":False}}):
            composed=safety_gate._composed_statuses(request)
            self.assertEqual(composed["human_execution_confirmation"],"not_required")
            blockers=safety_gate._semantic_conformance_reasons(request)
            self.assertNotIn("semantic_status_mismatch:human_execution_confirmation",blockers)
            gate=safety_gate._evaluate_semantic_statuses(
                request,SimpleNamespace(to_dict=lambda: {}))
            self.assertFalse(gate.allowed)
            self.assertIn("trusted_not_required_verifier_unavailable",gate.blockers)
            self.assertNotIn("semantic_status_mismatch:human_execution_confirmation",
                             gate.blockers)
