"""Stateless gRPC scoring service; authoritative decisions remain API-owned."""

import hmac
import json
import os
from concurrent.futures import ThreadPoolExecutor

import grpc

from backend.engine import score_transaction
from services import risk_pb2, risk_pb2_grpc


class RiskScoring(risk_pb2_grpc.RiskScoringServicer):
    def Health(self, request, context):
        return risk_pb2.HealthResponse(ready=bool(os.environ.get("RISK_API_KEY")))

    def Score(self, request, context):
        expected = os.environ.get("RISK_API_KEY", "")
        supplied = dict(context.invocation_metadata()).get("x-api-key", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "Invalid service key")
        try:
            decision = score_transaction(
                json.loads(request.transaction_json), json.loads(request.history_json),
                set(request.device_cards), request.fraud_neighbors, json.loads(request.rules_json))
        except (ValueError, TypeError, KeyError) as error:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, type(error).__name__)
        return risk_pb2.ScoreResponse(decision_json=json.dumps(decision))


def make_server(address):
    server = grpc.server(ThreadPoolExecutor(max_workers=8))
    risk_pb2_grpc.add_RiskScoringServicer_to_server(RiskScoring(), server)
    port = server.add_insecure_port(address)
    if not port:
        raise RuntimeError("Could not bind risk service")
    return server, port


def remote_score(target, transaction, history, cards, fraud_neighbors, rules):
    with grpc.insecure_channel(target) as channel:
        response = risk_pb2_grpc.RiskScoringStub(channel).Score(
            risk_pb2.ScoreRequest(transaction_json=json.dumps(transaction),
                                 history_json=json.dumps(history), device_cards=sorted(cards),
                                 fraud_neighbors=fraud_neighbors, rules_json=json.dumps(rules)),
            timeout=3, metadata=(("x-api-key", os.environ.get("RISK_API_KEY", "")),))
    return json.loads(response.decision_json)


if __name__ == "__main__":
    import sys
    if "--healthcheck" in sys.argv:
        with grpc.insecure_channel("127.0.0.1:50051") as channel:
            health = risk_pb2_grpc.RiskScoringStub(channel).Health(risk_pb2.HealthRequest(), timeout=2)
        sys.exit(0 if health.ready else 1)
    server, _ = make_server("[::]:50051")
    server.start()
    server.wait_for_termination()
