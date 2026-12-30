"""One private, fresh session for Crafter or the QA reviewer. The brief goes in on stdin."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

BUNDLED = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
TRIES = 3


class Unusable(ValueError):
    """An answer the checks turned down for a reason the agent can put right itself."""


def plain(answer):
    """Agents often wrap JSON in a code fence. Take the contents of a single one."""
    fence = re.fullmatch(r"```(?:json)?\s*\n(.*)\n```", answer.strip(), re.S)
    return fence[1] if fence else answer


def settle(folder, use, images=()):
    """Ask, then use the answer, which is told which go it is. If the checks turn it down, show the agent why and ask again,
    because overnight there is nobody else to. Every brief and answer is kept. A fault on this Mac is never sent."""
    brief = prompt = (folder/"prompt.md").read_text(encoding="utf-8")
    for n in range(1, TRIES+1):
        reply = ask(prompt, folder, images)
        (folder/"answer.md").write_text(reply+"\n", encoding="utf-8")
        try:
            return use(n)
        except Unusable as exc:
            if n == TRIES:
                raise
            print(f"Asking again. {exc}", flush=True)
            prompt = (f"{brief}\n\n## Your last answer\n{plain(reply).strip()}\n\n## Why it can't be used yet\n{exc}\n\n"
                      "Put that right, leave the rest alone and return the whole answer again.")
            (folder/"answer.md").rename(folder/f"answer-{n}.md")
            (folder/f"prompt-{n+1}.md").write_text(prompt, encoding="utf-8")


def ask(prompt, folder, images=()):
    """The agent has no job writing to the repository. Images are sent only when the caller lists them."""
    cli = shutil.which("codex") or (str(BUNDLED) if BUNDLED.is_file() else None)
    other = f"The brief is saved, so a fresh agent can answer {folder/'prompt.md'} instead. Then use --finish {folder}."
    if not cli:
        raise ValueError("Install the Codex CLI and sign in with ChatGPT first. " + other)
    with tempfile.TemporaryDirectory(prefix="scout-agent-") as tmp:
        answer = Path(tmp) / "answer.txt"
        args = [cli, "exec", *(part for image in images for part in ("--image", str(image))),
                "--ephemeral", "--no-read-memories", "--no-subagents",
                "--sandbox", "read-only", "--skip-git-repo-check", "--web-search", "disabled",
                "--output-last-message", str(answer), "-"]
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "CODEX_API_KEY")}
        result = subprocess.run(args, input=prompt, text=True, cwd=tmp, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)
        if result.returncode or not answer.is_file():
            (folder / "failure.log").write_text(result.stderr, encoding="utf-8")
            raise ValueError(f"Codex did not complete the session. See {folder/'failure.log'}. " + other)
        text = answer.read_text(encoding="utf-8").strip()
        if not text:
            raise ValueError("The agent sent an empty answer. " + other)
        return text
