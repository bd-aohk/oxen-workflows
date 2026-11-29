#!/usr/bin/env python3
"""Small, dependency-free client for the Oxen.ai HTTP API.

Covers what the oxen-workflows skill needs:
  * Inference: chat (text + vision), image generate/edit, video, audio, async queue
  * Repositories: repos, branches, files, import-from-URL, workspaces, data frames,
    compare/diff, merge
  * Fine-tuning: jobs, checkpoints, deploy, model sleep/wake
  * Evaluations: batch inference over a repo dataset

Safety rules built in:
  * The API key is read from the OXEN_API_KEY environment variable at call time.
    It is never written to disk, logged or put in a URL. Catalog reads (models,
    search, pricing, request schemas) are public and work without a key.
  * Anything that spends Oxen credits (inference, fine-tune runs, deploys,
    evaluations) is refused unless spending is switched on with
    allow_spend=True or OXEN_ALLOW_SPEND=1. A refused call raises SpendBlocked
    carrying the request it would have sent, so a workflow can be dry-run and
    reviewed first.
  * dry_run=True (or OXEN_DRY_RUN=1) records every request and sends nothing.

Endpoints follow docs.oxen.ai (read 2026-11-03). Where the docs disagree with
themselves or leave a gap, the method says so in its docstring (look for
"UNVERIFIED"). Verify those against a live server before relying on them.
"""
from __future__ import annotations

import json
import mimetypes
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Union
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

DEFAULT_HOST = "https://hub.oxen.ai"
TERMINAL_GENERATION = {"succeeded", "failed", "cancelled", "canceled", "completed", "errored"}
TERMINAL_FINE_TUNE = {"completed", "errored", "stopped", "deployed"}
TERMINAL_EVALUATION = {"completed", "errored", "cancelled"}

FileSpec = Union[str, Tuple[str, bytes], Tuple[str, bytes, str]]


class OxenError(Exception):
    def __init__(self, status: int, message: str, body: Any = None, method: str = "", path: str = ""):
        super().__init__(f"{method} {path} -> HTTP {status}: {message}")
        self.status = status
        self.body = body
        self.method = method
        self.path = path


class SpendBlocked(Exception):
    """Raised instead of sending a request that would spend Oxen credits."""

    def __init__(self, preview: Dict[str, Any]):
        super().__init__(
            "This call spends Oxen credits and spending is off. "
            "Set allow_spend=True or OXEN_ALLOW_SPEND=1 after a person approves it. "
            f"Request: {preview['method']} {preview['path']}"
        )
        self.preview = preview


@dataclass
class Response:
    status: int
    headers: Dict[str, str]
    body: bytes

    def json(self) -> Any:
        if not self.body:
            return None
        return json.loads(self.body.decode("utf-8"))


Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Response]


def _urllib_transport(method: str, url: str, headers: Dict[str, str], data: Optional[bytes], timeout: float) -> Response:
    req = urlrequest.Request(url, data=data, method=method, headers=headers)
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return Response(resp.status, dict(resp.headers.items()), resp.read())
    except urlerror.HTTPError as exc:  # non-2xx still has a body worth reading
        return Response(exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read() or b"")


def _quote_path(path: str) -> str:
    return "/".join(urlparse.quote(part, safe="") for part in path.strip("/").split("/") if part != "")


def _encode_multipart(fields: Dict[str, Any], files: Sequence[Tuple[str, str, bytes, str]]) -> Tuple[bytes, str]:
    boundary = "----oxenworkflows" + uuid.uuid4().hex
    out: List[bytes] = []
    for name, value in fields.items():
        if value is None:
            continue
        out.append(f"--{boundary}\r\n".encode())
        out.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        out.append(str(value).encode("utf-8") + b"\r\n")
    for field_name, filename, content, ctype in files:
        out.append(f"--{boundary}\r\n".encode())
        out.append(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode()
        )
        out.append(content + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


def _load_file(spec: FileSpec) -> Tuple[str, bytes, str]:
    if isinstance(spec, str):
        with open(spec, "rb") as fh:
            content = fh.read()
        name = os.path.basename(spec)
    else:
        name, content = spec[0], spec[1]
        if len(spec) > 2:
            return name, content, spec[2]  # type: ignore[misc]
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return name, content, ctype


@dataclass
class OxenClient:
    host: str = field(default_factory=lambda: os.environ.get("OXEN_HOST", DEFAULT_HOST))
    author_name: Optional[str] = field(default_factory=lambda: os.environ.get("OXEN_AUTHOR_NAME"))
    author_email: Optional[str] = field(default_factory=lambda: os.environ.get("OXEN_AUTHOR_EMAIL"))
    allow_spend: bool = field(default_factory=lambda: os.environ.get("OXEN_ALLOW_SPEND") == "1")
    dry_run: bool = field(default_factory=lambda: os.environ.get("OXEN_DRY_RUN") == "1")
    timeout: float = 120.0
    transport: Transport = _urllib_transport
    sent: List[Dict[str, Any]] = field(default_factory=list)  # request log, never holds the key

    # ------------------------------------------------------------------ core
    def _api_key(self) -> str:
        key = os.environ.get("OXEN_API_KEY")
        if not key and not self.dry_run:
            raise RuntimeError(
                "OXEN_API_KEY is not set. The person sets it in their own environment; "
                "never paste a key into chat, code or files."
            )
        return key or ""

    def _author(self, name_key: str = "name", email_key: str = "email") -> Dict[str, str]:
        out: Dict[str, str] = {}
        if self.author_name:
            out[name_key] = self.author_name
        if self.author_email:
            out[email_key] = self.author_email
        return out

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Optional[Dict[str, Any]] = None,
        fields: Optional[Dict[str, Any]] = None,
        files: Optional[Sequence[Tuple[str, str, bytes, str]]] = None,
        raw_body: Optional[bytes] = None,
        content_type: Optional[str] = None,
        spends: bool = False,
        raw: bool = False,
        public: bool = False,
    ) -> Any:
        query = {k: v for k, v in (params or {}).items() if v is not None}
        url = self.host.rstrip("/") + path + ("?" + urlparse.urlencode(query, doseq=True) if query else "")
        preview = {
            "method": method,
            "path": path,
            "params": query or None,
            "json": json_body,
            "fields": fields,
            "files": [f[1] for f in files] if files else None,
            "spends": spends,
        }
        if spends and not self.allow_spend and not self.dry_run:
            raise SpendBlocked(preview)
        self.sent.append(preview)
        if self.dry_run:
            return {"dry_run": True, "request": preview}

        headers = {"Accept": "application/json"}
        key = os.environ.get("OXEN_API_KEY")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        elif not public:
            self._api_key()  # raises with the setup message
        data: Optional[bytes] = None
        if files is not None or fields is not None:
            data, ctype = _encode_multipart(fields or {}, files or [])
            headers["Content-Type"] = ctype
        elif json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw_body is not None:
            data = raw_body
            headers["Content-Type"] = content_type or "application/octet-stream"

        resp = self.transport(method, url, headers, data, self.timeout)
        if resp.status >= 400:
            try:
                body = resp.json()
            except Exception:
                body = resp.body.decode("utf-8", "replace")
            msg = body.get("status_message") or body.get("error") or body.get("message") if isinstance(body, dict) else str(body)
            raise OxenError(resp.status, str(msg)[:500], body, method, path)
        if raw:
            return resp.body
        try:
            return resp.json()
        except ValueError:
            return resp.body

    def _repo(self, namespace: str, repo: str) -> str:
        return f"/api/repos/{_quote_path(namespace)}/{_quote_path(repo)}"

    @staticmethod
    def _poll(fetch: Callable[[], Dict[str, Any]], status_of: Callable[[Dict[str, Any]], str], terminal: Iterable[str],
              interval: float, timeout: float, sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
        terminal = set(terminal)
        deadline = time.monotonic() + timeout
        while True:
            obj = fetch()
            status = (status_of(obj) or "").lower()
            if status in terminal or obj.get("dry_run"):
                return obj
            if time.monotonic() >= deadline:
                raise TimeoutError(f"still '{status}' after {timeout}s")
            sleep(interval)

    # ------------------------------------------------------------- inference
    def list_models(self, **params: Any) -> Any:
        """GET /api/ai/models. Filters are passed through as query params."""
        return self.request("GET", "/api/ai/models", params=params, public=True)

    def search_models(self, query: str, **params: Any) -> Any:
        return self.request("GET", "/api/ai/models/search", params={"search": query, **params}, public=True)

    def featured_models(self) -> Any:
        return self.request("GET", "/api/ai/models/featured", public=True)

    def model_request_schema(self, model_id: str) -> Dict[str, Any]:
        """The model's own JSON Schema for its parameters (from GET /api/ai/models/{id}).
        The queue only validates at run time, so check requests against it first."""
        obj = self.get_model(model_id)
        model = obj.get("model", obj) if isinstance(obj, dict) else {}
        return model.get("request_schema") or {}

    def get_model(self, model_id: str) -> Any:
        return self.request("GET", f"/api/ai/models/{_quote_path(model_id)}", public=True)

    def chat(self, model: str, messages: List[Dict[str, Any]], **options: Any) -> Any:
        """POST /api/ai/chat/completions (OpenAI format). For vision, put
        {"type": "image_url", "image_url": {"url": ...}} parts in a message's content.
        Fine-tuned models are addressed as "oxen:<name>"."""
        body = {"model": model, "messages": messages, **options}
        return self.request("POST", "/api/ai/chat/completions", json_body=body, spends=True)

    def generate_image(self, model: str, prompt: str, **options: Any) -> Any:
        """POST /api/ai/images/generate. Options seen in the docs: num_inference_steps,
        guidance_scale, width, height, num_images, seed. Returns images[{url,width,height}]."""
        return self.request("POST", "/api/ai/images/generate", json_body={"model": model, "prompt": prompt, **options}, spends=True)

    def edit_image(self, model: str, prompt: str, input_image: Union[str, List[str]], **options: Any) -> Any:
        """POST /api/ai/images/edit. input_image is a URL, or a list of URLs for
        multi-image edit models."""
        body = {"model": model, "prompt": prompt, "input_image": input_image, **options}
        return self.request("POST", "/api/ai/images/edit", json_body=body, spends=True)

    def generate_video(self, model: str, prompt: str, **options: Any) -> Any:
        """POST /api/ai/videos/generate. Synchronous and slow; prefer queue_submit
        for video. Model-specific options (duration, aspect_ratio, image urls...)
        are passed through: see references/oxen-api.md for each model."""
        return self.request("POST", "/api/ai/videos/generate", json_body={"model": model, "prompt": prompt, **options}, spends=True)

    def generate_audio(self, model: str, prompt: str, **options: Any) -> Any:
        """POST /api/ai/audio/generate. Model-specific options pass through."""
        return self.request("POST", "/api/ai/audio/generate", json_body={"model": model, "prompt": prompt, **options}, spends=True)

    def queue_submit(self, model: str, prompt: Optional[str] = None, *, num_generations: int = 1,
                     target_namespace: Optional[str] = None, target_repo: Optional[str] = None,
                     target_directory: Optional[str] = None, workbench_session_id: Optional[str] = None,
                     **options: Any) -> Any:
        """POST /api/ai/queue: image, video and audio models only. Returns at once with
        generations[{generation_id, status}]. Outputs are written into the Oxen repo
        target_namespace/target_repo/target_directory (default repo "playground"), so
        point them at the project's repo to version them from the start.
        num_generations: keep to 1-4 (guide limit; the schema says 12). Model params
        are only validated at run time: a bad one shows up as status "failed"."""
        if not 1 <= num_generations <= 4:
            raise ValueError("num_generations must be 1-4; call again for more")
        body: Dict[str, Any] = {"model": model, "num_generations": num_generations, **options}
        if prompt is not None:
            body["prompt"] = prompt
        for key, val in (("target_namespace", target_namespace), ("target_repo", target_repo),
                         ("target_directory", target_directory), ("workbench_session_id", workbench_session_id)):
            if val is not None:
                body[key] = val
        return self.request("POST", "/api/ai/queue", json_body=body, spends=True)

    def queue_get(self, generation_id: str) -> Any:
        """GET /api/ai/queue/{id}: status, result_url on success, error_message on failure."""
        return self.request("GET", f"/api/ai/queue/{_quote_path(generation_id)}")

    def queue_list(self, **params: Any) -> Any:
        return self.request("GET", "/api/ai/queue", params=params)

    def queue_cancel(self, generation_id: str) -> Any:
        return self.request("DELETE", f"/api/ai/queue/{_quote_path(generation_id)}")

    def queue_retry(self, generation_id: str) -> Any:
        return self.request("POST", f"/api/ai/queue/{_quote_path(generation_id)}/retry", spends=True)

    def wait_for_generation(self, generation_id: str, interval: float = 5.0, timeout: float = 1800.0, sleep=time.sleep) -> Dict[str, Any]:
        def fetch() -> Dict[str, Any]:
            obj = self.queue_get(generation_id)
            return obj.get("generation", obj) if isinstance(obj, dict) else {}
        return self._poll(fetch, lambda o: o.get("status", ""), TERMINAL_GENERATION, interval, timeout, sleep)

    def list_generations(self, **params: Any) -> Any:
        return self.request("GET", "/api/ai/generations", params=params)

    def get_generation(self, generation_id: str) -> Any:
        """Full row, including cost. Re-GET to re-sign expired (1 h) URLs."""
        return self.request("GET", f"/api/ai/generations/{_quote_path(generation_id)}")

    def queue_and_wait(self, model: str, prompt: Optional[str] = None, interval: float = 5.0,
                       timeout: float = 1800.0, sleep=time.sleep, **options: Any) -> List[Dict[str, Any]]:
        """Enqueue, then poll every generation to a terminal state. Returns the rows."""
        submitted = self.queue_submit(model, prompt, **options)
        if isinstance(submitted, dict) and submitted.get("dry_run"):
            return [submitted]
        ids = [g["generation_id"] for g in submitted.get("generations", [])]
        return [self.wait_for_generation(i, interval=interval, timeout=timeout, sleep=sleep) for i in ids]

    def create_workbench_session(self, namespace: str, repo: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        """Group a workflow run's generations (payload is free JSON up to 1 MB)."""
        return self.request("POST", self._repo(namespace, repo) + "/workbench/sessions", json_body={"payload": payload or {}})

    def workbench_history(self, namespace: str, repo: str, session_id: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + "/workbench/history",
                            params={"filter[workbench_session_id]": session_id})

    def resolve_references(self, namespace: str, repo: str, urls: List[str]) -> Any:
        """Re-sign or commit-pin output URLs (up to 100) before chaining them into the
        next step: returns resolved_url / pinned_url per input."""
        if len(urls) > 100:
            raise ValueError("at most 100 urls per call")
        return self.request("POST", self._repo(namespace, repo) + "/workbench/references/resolve", json_body={"urls": urls})

    # ------------------------------------------------------------ repositories
    def create_repo(self, namespace: str, name: str, description: str = "", is_public: bool = False,
                    readme: Optional[str] = None) -> Any:
        """POST /api/repos. A 409 means it already exists and is returned as such.
        Pass readme to make an initial commit: workspaces need an existing branch."""
        body: Dict[str, Any] = {"namespace": namespace, "name": name, "description": description, "is_public": is_public}
        user = self._author()
        if user:
            body["user"] = user
        if readme is not None:
            body["files"] = [{"path": "README.md", "contents": {"Text": readme}, **({"user": user} if user else {})}]
        try:
            return self.request("POST", "/api/repos", json_body=body)
        except OxenError as exc:
            if exc.status == 409:
                return {"status": "exists", "namespace": namespace, "name": name}
            raise

    def get_repo(self, namespace: str, repo: str) -> Any:
        return self.request("GET", self._repo(namespace, repo))

    def list_branches(self, namespace: str, repo: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + "/branches")

    def create_branch(self, namespace: str, repo: str, new_name: str, from_name: str = "main") -> Any:
        """Idempotent: returns the branch if it already exists. Keep names free of '/'."""
        if "/" in new_name:
            raise ValueError("branch names with '/' are ambiguous in {revision}/{path} resources")
        return self.request("POST", self._repo(namespace, repo) + "/branches", json_body={"new_name": new_name, "from_name": from_name})

    def upload_files(self, namespace: str, repo: str, branch: str, dst_dir: str, files: Sequence[FileSpec], message: str) -> Any:
        """PUT /file/{branch}/{dir}: upload one or more files and commit in one call."""
        loaded = [("files[]", *_load_file(f)) for f in files]
        resource = _quote_path(f"{branch}/{dst_dir}") if dst_dir else _quote_path(branch)
        fields = {"message": message, **self._author()}
        return self.request("PUT", self._repo(namespace, repo) + f"/file/{resource}", fields=fields, files=loaded)

    def download_file(self, namespace: str, repo: str, revision: str, path: str, **params: Any) -> bytes:
        """GET /file/{rev}/{path}. width/height resize images; thumbnail=true and
        timestamp=<s> give a video frame."""
        return self.request("GET", self._repo(namespace, repo) + f"/file/{_quote_path(revision + '/' + path)}", params=params, raw=True)

    def import_url(self, namespace: str, repo: str, branch: str, dst_dir: str, download_url: str,
                   filename: Optional[str] = None, message: str = "Import generation", source_auth: Optional[str] = None) -> Any:
        """POST /import/{branch}/{dir}: Oxen downloads the URL and commits it (one commit
        per call). Ideal for saving a generation's result_url. source_auth is a header
        value sent to the source, only when the source needs one."""
        body: Dict[str, Any] = {"download_url": download_url, "message": message, **self._author()}
        if filename:
            body["filename"] = filename
        if source_auth:
            body["auth"] = source_auth
        resource = _quote_path(f"{branch}/{dst_dir}") if dst_dir else _quote_path(branch)
        return self.request("POST", self._repo(namespace, repo) + f"/import/{resource}", json_body=body)

    def list_dir(self, namespace: str, repo: str, revision: str, path: str = "", **params: Any) -> Any:
        resource = _quote_path(f"{revision}/{path}") if path else _quote_path(revision)
        return self.request("GET", self._repo(namespace, repo) + f"/dir/{resource}", params=params)

    def file_metadata(self, namespace: str, repo: str, revision: str, path: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/metadata/{_quote_path(revision + '/' + path)}")

    def file_history(self, namespace: str, repo: str, branch: str, path: str, page: int = 1, page_size: int = 50) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/branches/{_quote_path(branch)}/versions/{_quote_path(path)}",
                            params={"page": page, "page_size": page_size})

    def index_directory(self, namespace: str, repo: str, branch: str, dir_path: str, output_path: str,
                        recursive: bool = True, message: str = "Index directory") -> Any:
        """POST /data_frames/from_directory/{branch}/{dir}: commit a CSV catalog of a dir."""
        body = {"output_path": output_path, "recursive": recursive, "commit_message": message,
                **self._author("user_name", "user_email")}
        return self.request("POST", self._repo(namespace, repo) + f"/data_frames/from_directory/{_quote_path(branch + '/' + dir_path)}", json_body=body)

    # -------------------------------------------------------------- workspaces
    def workspace_get_or_create(self, namespace: str, repo: str, branch: str, workspace_id: Optional[str] = None,
                                name: Optional[str] = None) -> Any:
        body: Dict[str, Any] = {"branch_name": branch, "workspace_id": workspace_id or str(uuid.uuid4())}
        if name:
            body["name"] = name
        return self.request("PUT", self._repo(namespace, repo) + "/workspaces/get_or_create", json_body=body)

    def workspace_add_files(self, namespace: str, repo: str, workspace_id: str, dst_dir: str, files: Sequence[FileSpec]) -> Any:
        """POST /workspaces/{id}/files/{dir}: one multipart 'file' part per file."""
        loaded = [("file", *_load_file(f)) for f in files]
        return self.request("POST", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/files/{_quote_path(dst_dir)}",
                            files=loaded)

    def workspace_changes(self, namespace: str, repo: str, workspace_id: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/changes")

    def workspace_mergeable(self, namespace: str, repo: str, workspace_id: str, branch: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/merge/{_quote_path(branch)}")

    def workspace_commit(self, namespace: str, repo: str, workspace_id: str, branch: str, message: str) -> Any:
        """POST /workspaces/{id}/merge/{branch}: every staged change becomes one commit.
        409 = a staged file also changed on the branch: make a new workspace and re-stage."""
        body = {"message": message, **self._author("author", "email")}
        return self.request("POST", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/merge/{_quote_path(branch)}", json_body=body)

    def workspace_delete(self, namespace: str, repo: str, workspace_id: str) -> Any:
        return self.request("DELETE", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}")

    def set_column_render(self, namespace: str, repo: str, workspace_id: str, path: str, column: str, func: str = "image") -> Any:
        """Show a data frame column as image/link/markdown/code on the hub. Staged;
        commit the workspace to keep it. Replaces that column's metadata wholesale."""
        body = {"column_name": column, "metadata": {"_oxen": {"render": {"func": func}}}}
        return self.request("POST", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/data_frames/columns/schema/metadata/{_quote_path(path)}",
                            json_body=body)

    def set_schema_metadata(self, namespace: str, repo: str, workspace_id: str, path: str, metadata: Dict[str, Any]) -> Any:
        """File-level schema metadata (run provenance). Replaces wholesale; '_oxen' is reserved."""
        if "_oxen" in metadata:
            raise ValueError("'_oxen' is reserved")
        return self.request("PUT", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/data_frames/schema/{_quote_path(path)}",
                            json_body={"metadata": metadata})

    # ------------------------------------------------------------- data frames
    def query_data_frame(self, namespace: str, repo: str, revision: str, path: str, **params: Any) -> Any:
        """GET /data_frames/{rev}/{path}. Options go as query params: page, page_size,
        columns, filter, sql (table is 'df'), sort_by, reverse, randomize, take."""
        return self.request("GET", self._repo(namespace, repo) + f"/data_frames/{_quote_path(revision + '/' + path)}", params=params)

    def workspace_data_frame(self, namespace: str, repo: str, workspace_id: str, path: str, **params: Any) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/data_frames/resource/{_quote_path(path)}", params=params)

    def workspace_index_data_frame(self, namespace: str, repo: str, workspace_id: str, path: str) -> Any:
        """UNVERIFIED route (not on the docs pages; matches the open-source server)."""
        return self.request("PUT", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/data_frames/resource/{_quote_path(path)}",
                            json_body={"is_indexed": True})

    def workspace_add_row(self, namespace: str, repo: str, workspace_id: str, path: str, row: Dict[str, Any]) -> Any:
        """UNVERIFIED route (not on the docs pages). If it 404s, use append_rows()."""
        return self.request("POST", self._repo(namespace, repo) + f"/workspaces/{_quote_path(workspace_id)}/data_frames/rows/resource/{_quote_path(path)}",
                            json_body={"data": row})

    def append_rows(self, namespace: str, repo: str, branch: str, path: str, rows: List[Dict[str, Any]], message: str) -> Any:
        """Documented route to grow a JSONL manifest: download it (if it exists), append
        the rows locally, upload and commit. Oxen diffs it row by row."""
        if not path.endswith(".jsonl"):
            raise ValueError("append_rows works on .jsonl manifests")
        existing = b""
        try:
            existing = self.download_file(namespace, repo, branch, path)
            if isinstance(existing, dict):  # dry run
                existing = b""
        except OxenError as exc:
            if exc.status != 404:
                raise
        if existing and not existing.endswith(b"\n"):
            existing += b"\n"
        new = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
        dst_dir, _, name = path.rpartition("/")
        return self.upload_files(namespace, repo, branch, dst_dir, [(name, existing + new, "application/jsonl")], message)

    # ------------------------------------------------------- compare and merge
    def compare_entries(self, namespace: str, repo: str, base: str, head: str, page: int = 1, page_size: int = 100) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/compare/{_quote_path(base)}..{_quote_path(head)}/entries",
                            params={"page": page, "page_size": page_size})

    def compare_file(self, namespace: str, repo: str, base: str, head: str, path: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/compare/{_quote_path(base)}..{_quote_path(head)}/file/{_quote_path(path)}")

    def compare_data_frames(self, namespace: str, repo: str, path: str, base: str, head: str, keys: List[str],
                            compare: List[str], display: Optional[List[str]] = None, compare_id: Optional[str] = None,
                            right_path: Optional[str] = None) -> Any:
        """Row-level diff of a data frame between two revisions (create, then read the diff)."""
        cid = compare_id or uuid.uuid4().hex
        body = {
            "compare_id": cid,
            "left": {"path": path, "version": base},
            "right": {"path": right_path or path, "version": head},
            "keys": [{"name": k} for k in keys],
            "compare": [{"left": c, "right": c} for c in compare],
            "display": [{"left": d, "right": d} for d in (display or [])],
        }
        self.request("POST", self._repo(namespace, repo) + "/compare/data_frames", json_body=body)
        return self.request("GET", self._repo(namespace, repo) + f"/compare/data_frames/{_quote_path(cid)}/diff", params={"page": 1})

    def mergeable(self, namespace: str, repo: str, base: str, head: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/merge/{_quote_path(base)}..{_quote_path(head)}")

    def merge(self, namespace: str, repo: str, base: str, head: str) -> Any:
        """POST /merge/base..head. 409 = conflict. Merging into a shared branch is a
        Dispose step: only on a person's yes."""
        return self.request("POST", self._repo(namespace, repo) + f"/merge/{_quote_path(base)}..{_quote_path(head)}", json_body=self._author())

    # ------------------------------------------------------------- fine-tuning
    def create_fine_tune(self, namespace: str, repo: str, resource: str, base_model: str, script_type: str,
                         training_params: Dict[str, Any], **extra: Any) -> Any:
        """POST /fine_tunes. resource is "<branch>/<path to parquet|csv|jsonl>".
        script_type: text_generation, text_chat_messages, image_generation, image_editing,
        multi_image_editing, image_to_text, image_to_video, text_to_video.
        Creating is free; run_fine_tune() spends."""
        body = {"resource": resource, "base_model": base_model, "script_type": script_type,
                "training_params": training_params, **extra}
        return self.request("POST", self._repo(namespace, repo) + "/fine_tunes", json_body=body)

    def run_fine_tune(self, namespace: str, repo: str, fine_tune_id: str) -> Any:
        return self.request("POST", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}/actions/run", spends=True)

    def stop_fine_tune(self, namespace: str, repo: str, fine_tune_id: str) -> Any:
        return self.request("POST", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}/actions/stop")

    def get_fine_tune(self, namespace: str, repo: str, fine_tune_id: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}")

    def list_fine_tunes(self, namespace: str, repo: str, **params: Any) -> Any:
        return self.request("GET", self._repo(namespace, repo) + "/fine_tunes", params=params)

    def fine_tune_logs(self, namespace: str, repo: str, fine_tune_id: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}/logs")

    def fine_tune_checkpoints(self, namespace: str, repo: str, fine_tune_id: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}/checkpoints")

    def wait_for_fine_tune(self, namespace: str, repo: str, fine_tune_id: str, interval: float = 30.0,
                           timeout: float = 6 * 3600.0, sleep=time.sleep) -> Dict[str, Any]:
        def fetch() -> Dict[str, Any]:
            obj = self.get_fine_tune(namespace, repo, fine_tune_id)
            return obj.get("fine_tune", obj) if isinstance(obj, dict) else {}
        return self._poll(fetch, lambda o: o.get("status", ""), TERMINAL_FINE_TUNE, interval, timeout, sleep)

    def deploy_fine_tune(self, namespace: str, repo: str, fine_tune_id: str) -> Any:
        """UNVERIFIED as a reference route (tutorials only): POST /fine_tunes/{id}/deploy."""
        return self.request("POST", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}/deploy", spends=True)

    def deploy_checkpoint(self, namespace: str, repo: str, fine_tune_id: str, step: Union[int, str],
                          deployment_type: str = "normal") -> Any:
        """POST /fine_tunes/{id}/checkpoints/{step}/deploy {"deployment_type": "fast"|"normal"}."""
        if deployment_type not in ("fast", "normal"):
            raise ValueError("deployment_type is 'fast' or 'normal'")
        return self.request("POST", self._repo(namespace, repo) + f"/fine_tunes/{_quote_path(fine_tune_id)}/checkpoints/{step}/deploy",
                            json_body={"deployment_type": deployment_type}, spends=True)

    def activate_model(self, model_id: str) -> Any:
        return self.request("POST", f"/api/ai/models/{_quote_path(model_id)}/activate", spends=True)

    def deactivate_model(self, model_id: str) -> Any:
        return self.request("POST", f"/api/ai/models/{_quote_path(model_id)}/deactivate")

    # ------------------------------------------------------------- evaluations
    def create_evaluation(self, namespace: str, repo: str, revision: str, path: str, prompt: str, model_id: str,
                          target_column: str, input_type: str = "text", output_type: str = "text", **options: Any) -> Any:
        """POST /evaluations/{rev}/{path}: run model_id (a uuid, not the oxen: slug) over
        every row, filling {column} placeholders in prompt. Options: is_sample,
        sample_count, batch_size, auto_commit, commit_message, target_branch,
        target_path, name. Results are committed as a data frame."""
        body = {"prompt": prompt, "model_id": model_id, "target_column": target_column,
                "input_type": input_type, "output_type": output_type, **options}
        return self.request("POST", self._repo(namespace, repo) + f"/evaluations/{_quote_path(revision + '/' + path)}", json_body=body, spends=True)

    def get_evaluation(self, namespace: str, repo: str, evaluation_id: str) -> Any:
        return self.request("GET", self._repo(namespace, repo) + f"/evaluations/{_quote_path(evaluation_id)}")

    def wait_for_evaluation(self, namespace: str, repo: str, evaluation_id: str, interval: float = 15.0,
                            timeout: float = 3 * 3600.0, sleep=time.sleep) -> Dict[str, Any]:
        def fetch() -> Dict[str, Any]:
            obj = self.get_evaluation(namespace, repo, evaluation_id)
            return obj.get("evaluation", obj) if isinstance(obj, dict) else {}
        return self._poll(fetch, lambda o: o.get("status", ""), TERMINAL_EVALUATION, interval, timeout, sleep)

    # --------------------------------------------------------------- recipes
    def save_generation(self, namespace: str, repo: str, branch: str, run_dir: str, result_url: str,
                        filename: str, record: Dict[str, Any], manifest: Optional[str] = None) -> Dict[str, Any]:
        """Version one generated asset with its provenance:
        1. import the result URL into <run_dir>/<filename> (one commit),
        2. append a manifest row (prompt, model, source evidence, verdicts...).
        Returns both commits."""
        imported = self.import_url(namespace, repo, branch, run_dir, result_url, filename=filename,
                                   message=f"Add {filename}")
        row = {"file": f"{run_dir}/{filename}", "source_url": result_url, **record}
        manifest_path = manifest or f"{run_dir}/manifest.jsonl"
        logged = self.append_rows(namespace, repo, branch, manifest_path, [row], f"Log {filename}")
        return {"file_commit": imported, "manifest_commit": logged, "row": row}


def generation_urls(result: Any) -> List[str]:
    """Pull output URLs out of any inference response shape seen in the docs."""
    urls: List[str] = []
    if isinstance(result, dict):
        for key in ("url", "result_url", "video_url", "audio_url"):
            if isinstance(result.get(key), str):
                urls.append(result[key])
        for key in ("images", "videos", "audios", "audio", "data", "generations", "outputs"):
            val = result.get(key)
            if isinstance(val, list):
                for item in val:
                    urls.extend(generation_urls(item))
            elif isinstance(val, dict):
                urls.extend(generation_urls(val))
    elif isinstance(result, list):
        for item in result:
            urls.extend(generation_urls(item))
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def validate_request(schema: Dict[str, Any], body: Dict[str, Any]) -> List[str]:
    """Light check of a request body against a model's request_schema: missing
    required fields, unknown fields (when the schema forbids them), enum and basic
    type mismatches. Returns a list of problems; empty means it looks fine."""
    problems: List[str] = []
    props = schema.get("properties") or {}
    for name in schema.get("required") or []:
        if name not in body:
            problems.append(f"missing required field '{name}'")
    types = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
    for name, value in body.items():
        spec = props.get(name)
        if spec is None:
            if schema.get("additionalProperties") is False and name not in ("model", "num_generations", "target_namespace",
                                                                             "target_repo", "target_directory", "workbench_session_id"):
                problems.append(f"unknown field '{name}'")
            continue
        if "enum" in spec and value not in spec["enum"]:
            problems.append(f"'{name}'={value!r} not in {spec['enum']}")
        declared = spec.get("type")
        allowed = declared if isinstance(declared, list) else [declared] if declared else []
        if allowed and not any(isinstance(value, types.get(t, object)) and not (t in ("integer", "number") and isinstance(value, bool))
                               for t in allowed if t in types):
            if "null" not in allowed or value is not None:
                problems.append(f"'{name}' should be {'/'.join(allowed)}")
    return problems
