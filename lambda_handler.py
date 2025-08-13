import awsgi
from app import app  # your Flask app object


def handler(event, context):
    if "httpMethod" not in event and "requestContext" in event:
        # Convert v2 HTTP API to v1 shape
        method = event["requestContext"]["http"]["method"]
        path = event["rawPath"]
        query = event.get("rawQueryString", "")

        # Minimal shape conversion
        event["httpMethod"] = method
        event["path"] = path
        event["queryStringParameters"] = (
            dict([q.split("=") for q in query.split("&") if "=" in q])
            if query
            else None
        )
    return awsgi.response(app, event, context)
