import csv
import io
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from graphql import build_schema, graphql_sync
from recovery import HERE, Decision, Ledger, Signal

schema = build_schema("""
type Query { case(event: ID!): Case }
type Case { event: ID!, invoice: ID!, status: String!, digest: String!, deliveries: Int!,
            proposal: Proposal!, decision: String, receipt: Receipt! }
type Proposal { reviewer: String!, citations: [Citation!]!, corpus: String!, policy: String! }
type Citation { id: ID!, revision: Int!, section: String!, instruction: String! }
type Receipt { receiptId: ID!, recordId: ID!, sourceHash: String!, expectedRevision: Int!,
               reviewer: String, status: String!, attempts: Int!, localEffects: Int!,
               before: Fields!, patch: Fields!, history: [Entry!]! }
type Entry { sequence: Int!, kind: String!, status: String! }
type Fields { Priority: String!, OwnerId: ID! }
""")


def export(db):
    stream = io.StringIO()
    writer = csv.writer(stream)
    rows = db.execute("SELECT * FROM recovery_metrics ORDER BY status")
    writer.writerow([col[0] for col in rows.description])
    writer.writerows(rows)
    return stream.getvalue()


class Handler(BaseHTTPRequestHandler):
    timeout = 5  # Bound idle header and body reads on the single local worker.

    def reply(self, status, value, mime="application/json"):
        data = (json.dumps(value) if mime == "application/json" else value).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin") in (
            None,
            "http://" + host,
        )

    def do_GET(self):
        if not self.local():
            return self.reply(403, "Loopback only")
        if self.path == "/metrics.csv":
            return self.reply(200, export(self.server.ledger.db), "text/csv")
        self.reply(404, "Use POST /graphql, /events or /decision")

    def do_POST(self):
        if not self.local():
            return self.reply(403, "Loopback only")
        ledger = self.server.ledger
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384 or self.headers.get_content_type() != "application/json":
                return self.reply(400, "Expected bounded JSON")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                return self.reply(400, "Expected object")
            if self.path == "/events":
                return self.reply(200, ledger.intake(Signal.model_validate(body)))
            if self.path == "/decision":
                return self.reply(200, ledger.decide(Decision.model_validate(body)))
            if self.path == "/graphql" and isinstance(body.get("query"), str):
                operation = body.get("operationName")
                if operation is not None and not isinstance(operation, str):
                    return self.reply(400, "Expected operation name")
                variables = body.get("variables")
                if variables is not None and not isinstance(variables, dict):
                    return self.reply(400, "Expected variables object")
                result = graphql_sync(
                    schema,
                    body["query"],
                    root_value={"case": lambda info, event: ledger.case(event)},
                    operation_name=operation,
                    variable_values=variables,
                )
                return self.reply(400 if result.errors else 200, result.formatted)
            self.reply(404, "Unknown request")
        except (ValueError, TypeError) as error:
            self.reply(409, str(error).splitlines()[0])
        except (OSError, TimeoutError):
            self.reply(503, "Local dependency unavailable")


def server(folder, port=5681):
    app = HTTPServer(("127.0.0.1", port), Handler)
    app.ledger = Ledger(folder)
    return app


if __name__ == "__main__":
    server(HERE.parent / ".runtime" / "billing").serve_forever()
