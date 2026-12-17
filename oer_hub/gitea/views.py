import json

from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from gitea.models import WebhookEvent
from gitea.services import (
    process_push_event,
    verify_webhook_signature,
)


@method_decorator(csrf_exempt, name="dispatch")
class GiteaWebhookView(View):
    def post(self, request, *args, **kwargs):
        signature = request.headers.get("X-Gitea-Signature", "")
        if not verify_webhook_signature(request.body, signature):
            return JsonResponse({"error": "Invalid signature"}, status=403)

        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({"error": "Invalid JSON"}, status=400)

        event_type = request.headers.get("X-Gitea-Event", "unknown")
        delivery_id = request.headers.get("X-Gitea-Delivery", "").strip()
        repo = (payload.get("repository") or {}).get("full_name", "")

        if (
            delivery_id
            and WebhookEvent.objects.filter(
                delivery_id=delivery_id, processed=True
            ).exists()
        ):
            return JsonResponse({"status": "duplicate", "event": event_type})

        event = WebhookEvent.objects.create(
            event_type=event_type,
            repository=repo,
            delivery_id=delivery_id,
            payload=payload,
        )

        try:
            if event_type == "push":
                process_push_event(payload)
            event.processed = True
            event.save(update_fields=["processed"])
        except Exception as exc:
            event.error_message = str(exc)
            event.save(update_fields=["error_message"])
            return JsonResponse({"error": str(exc)}, status=500)

        return JsonResponse({"status": "ok", "event": event_type})
