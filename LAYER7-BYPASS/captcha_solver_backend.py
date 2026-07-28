import base64
import json
import os
import urllib.request
from typing import Any, Dict, List, Optional


class SolverBackend:
    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        self.env = env or os.environ

    def get_solver_status(self) -> Dict[str, Any]:
        providers = []
        if self.env.get("OPENAI_API_KEY") and self.env.get("OPENAI_API_KEY") != "sk-":
            providers.append("openai")
        if self.env.get("GOOGLE_API_KEY") and self.env.get("GOOGLE_API_KEY") != "AIza":
            providers.append("gemini")
        remote_endpoint = self.env.get("CAPTCHA_SOLVER_ENDPOINT")
        if remote_endpoint:
            providers.append("remote")
        return {
            "ready": bool(providers),
            "providers": providers,
            "message": "solver ready" if providers else "no usable API keys configured",
        }

    def solve_recaptcha_task(self, task: Dict[str, Any], env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        if env is not None:
            self.env = env
        status = self.get_solver_status()
        if not status["ready"]:
            return {
                "status": "unavailable",
                "message": "missing api keys for recaptcha solving",
                "solution": None,
            }

        provider = task.get("provider") or ("remote" if "remote" in status["providers"] else ("openai" if "openai" in status["providers"] else "gemini"))
        image_paths: List[str] = task.get("image_paths", []) or []
        if not image_paths:
            return {"status": "error", "message": "No images supplied", "solution": None}

        if provider == "remote":
            endpoint = self.env.get("CAPTCHA_SOLVER_ENDPOINT")
            if not endpoint:
                return {"status": "error", "message": "Remote solver endpoint not configured", "solution": None}
            try:
                payload = {
                    "image_base64": self._encode_image(image_paths[0]),
                    "provider": task.get("provider") or "remote",
                    "prompt": task.get("prompt") or "Describe the primary item visible in this image in one short phrase.",
                }
                req = urllib.request.Request(
                    endpoint,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as response:
                    body = response.read().decode("utf-8", errors="ignore")
                    data = json.loads(body) if body else {}
                return {
                    "status": data.get("status", "solved"),
                    "provider": provider,
                    "message": data.get("message", "captcha solved"),
                    "solution": data.get("solution") or data.get("answer"),
                }
            except Exception as exc:
                return {"status": "error", "message": f"Remote solver failed: {exc}", "solution": None}

        if provider == "openai":
            try:
                from openai import OpenAI
            except Exception as exc:  # pragma: no cover
                return {"status": "error", "message": f"OpenAI dependency unavailable: {exc}", "solution": None}
            client = OpenAI(api_key=self.env["OPENAI_API_KEY"])
            payload = self._encode_image(image_paths[0])
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are solving a captcha. Respond with a short answer."},
                    {"role": "user", "content": [
                        {"type": "text", "text": "Describe the primary item visible in this image in one short phrase."},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{payload}"}},
                    ]},
                ],
                temperature=0,
                max_tokens=64,
            )
            answer = response.choices[0].message.content.strip()
            return {"status": "solved", "provider": provider, "message": "captcha solved", "solution": answer}

        if provider == "gemini":
            try:
                from google import genai
            except Exception as exc:  # pragma: no cover
                return {"status": "error", "message": f"Gemini dependency unavailable: {exc}", "solution": None}
            client = genai.Client(api_key=self.env["GOOGLE_API_KEY"])
            payload = self._encode_image(image_paths[0])
            response = client.models.generate_content(
                model="gemini-2.0-flash",
                contents=[
                    {"role": "user", "parts": [
                        {"text": "Describe the primary item visible in this image in one short phrase."},
                        {"inline_data": {"mime_type": "image/png", "data": payload}},
                    ]}
                ],
            )
            answer = getattr(response, "text", "") or ""
            return {"status": "solved", "provider": provider, "message": "captcha solved", "solution": answer.strip()}

        return {"status": "error", "message": "Unsupported provider", "solution": None}

    def _encode_image(self, image_path: str) -> str:
        with open(image_path, "rb") as handle:
            return base64.b64encode(handle.read()).decode("utf-8")


def get_solver_status(env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    return SolverBackend(env=env).get_solver_status()


def solve_recaptcha_task(task: Dict[str, Any], env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    return SolverBackend(env=env).solve_recaptcha_task(task, env=env)
