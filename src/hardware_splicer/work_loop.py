#!/usr/bin/python3 -I
"""A pair of hands for a model that can only chat. It runs inside the walls of ``work_wall`` like any agent's program; the model itself is asked by HS outside.

In, one line of JSON each: {"say": a sentence} or {"answer": what the model replied} or {"failed": why it did not}.
Out: the acts of ``work_words``, and {"do": "ask", "text", "files"}: what the model is asked next.

The model answers in blocks of one strict form (``FORM``). A reply that does not hold to it is sent back with what was wrong; nothing is guessed from prose.
"""
import html
import json
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~/.loop")
FORM = """You have no tools of your own here. You work through blocks, and get back what came of them. Your whole reply is blocks, one after the other, each of this form:

@@SAY
one or two plain sentences for the person
@@END
@@RUN
one or more shell commands, run by bash on the desk (put set -e first: else a line that fails does not stop the ones after it)
@@END
@@FILE design/some/file.txt
the whole file, never shortened
@@END
@@SEE design/pictures/one.png
@@END

RUN, FILE and SEE are carried out in order, and you are shown the output (SEE gives you the picture or file with the next message). Look before you change: run, read the output, then go on.
Every reply costs the person a minute or two of waiting. So put everything you can into one: read all the files you need at once, write several files and run what tests them in the same reply.
When all is done and you have seen that it is, or when you need an answer from the person, send a reply that says so and ends with one more block:
@@DONE
@@END
DONE counts only in a reply without RUN and SEE: you have not seen yet what came of those.
Write nothing outside the blocks. Put the whole reply into one plain code block, so that no sign in it is lost."""
BLOCK = re.compile(r"^@@(SAY|RUN|FILE|SEE|DONE)(?:[ \t]+(\S[^\n]*?))?[ \t]*\n(.*?)^@@END[ \t]*$", re.S | re.M)
MOST_OUT, MOST_TALK, ROUNDS = 9000, 110_000, 40


def out(**act: object) -> None:
    print(json.dumps(act, ensure_ascii=False), flush=True)


def blocks(reply: str) -> tuple[list[tuple[str, str, str]], str]:
    """([(kind, what follows it on its line, body)], what was wrong with the form)."""
    if "&lt;" in reply or "&gt;" in reply or "&amp;" in reply:
        reply = html.unescape(reply)
    found = [(m[1], m[2] or "", m[3]) for m in BLOCK.finditer(reply)]
    if not found:
        return [], "Your reply held no block of the form asked for. Send it again as blocks only."
    if len(re.findall(r"^@@(?:SAY|RUN|FILE|SEE|DONE)\b", reply, re.M)) != len(found):
        return [], "A block in your reply has no @@END, so none was carried out. Send the whole reply again."
    return found, ""


class Loop:
    def __init__(self) -> None:
        os.makedirs(HOME, exist_ok=True)
        self.at, self.n = os.path.join(HOME, "talk.json"), 0
        try:
            with open(self.at, encoding="utf-8") as fh:
                self.talk = json.load(fh)
        except (OSError, ValueError):
            self.talk = []
        self.waiting: list[str] = []

    def keep(self, who: str, text: str) -> None:
        self.talk.append([who, text])
        with open(self.at + ".new", "w", encoding="utf-8") as fh:
            json.dump(self.talk, fh, ensure_ascii=False)
        os.replace(self.at + ".new", self.at)

    def prompt(self) -> str:
        """The whole talk, for a page that remembers nothing: its beginning always, then as much of the end as fits."""
        rows = [f"### {'YOU REPLIED' if who == 'you' else 'YOU ARE TOLD'}\n{text}" for who, text in self.talk]
        first, rest, size = rows[:1], [], len(rows[0])
        for row in reversed(rows[1:]):
            size += len(row)
            if size > MOST_TALK:
                rest.append("### (a part of the talk is left out here; notes.md has what mattered)")
                break
            rest.append(row)
        return "\n\n".join([FORM, *first, *reversed(rest), "### Now reply, in blocks only."])

    def listen(self) -> dict | None:
        """The model's answer. Sentences of the person that come meanwhile are kept for the next message."""
        for line in sys.stdin:
            said = json.loads(line)
            if "say" in said:
                self.waiting.append(said["say"])
            else:
                return said
        return None

    def step(self, what: str, **more: object) -> str:
        self.n += 1
        out(do="step", id=f"{os.getpid()}-{self.n}", what=what, **more)
        return f"{os.getpid()}-{self.n}"

    def run(self, command: str) -> str:
        step = self.step("run", command=command)
        try:
            q = subprocess.run(["bash", "-c", command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1200)
            code, text = q.returncode, q.stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired as exc:
            code, text = 124, (exc.stdout or b"").decode("utf-8", "replace") + "\n(cut off after 20 minutes)"
        out(do="done", id=step, ok=code == 0, out=text[-4000:])
        return f"RUN ended with {code}:\n{text if len(text) <= MOST_OUT else text[:MOST_OUT // 3] + chr(10) + '... (middle left out) ...' + chr(10) + text[-2 * MOST_OUT // 3:]}"

    def write(self, path: str, body: str) -> str:
        step = self.step("write", path=path)
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            why = ""
        except OSError as exc:
            why = str(exc)
        out(do="done", id=step, ok=not why, out=why)
        return f"FILE {path}: {why or 'written'}"

    def turn(self) -> bool:
        """One turn, from a sentence to the model's DONE; False when nobody speaks any more."""
        files: list[str] = []
        for _ in range(ROUNDS):
            if self.waiting:
                self.keep("told", "The person writes:\n" + "\n\n".join(self.waiting))
                self.waiting = []
            text = self.prompt()
            out(do="ask", text=text, files=files)
            said = self.listen()
            if said is None:
                return False
            if said.get("failed"):
                out(do="end", ok=False, text=said["failed"])
                return True
            reply = said.get("answer") or ""
            out(do="used", read=len(text) // 4, written=len(reply) // 4, seconds=0)
            self.keep("you", reply)
            found, wrong = blocks(reply)
            if wrong:
                self.keep("told", wrong)
                continue
            came, files = [], []
            for kind, at, body in found:
                if kind == "SAY":
                    out(do="text", text=body.strip())
                elif kind == "RUN":
                    came.append(self.run(body))
                elif kind == "FILE":
                    came.append(self.write(at, body) if at else "FILE without a path: not written")
                elif kind == "SEE":
                    files.append(at)
                    came.append(f"SEE {at}: it comes with this message, if it is on the desk")
            unseen = any(kind in ("RUN", "SEE") for kind, _, _ in found)
            if found[-1][0] == "DONE" and unseen:
                came.append("You are not done: you wrote DONE before you had seen what is above. Read it, go on, and end in a reply without RUN and SEE.")
            if found[-1][0] == "DONE" and not self.waiting and not unseen:
                if came:
                    self.keep("told", "\n\n".join(came))
                out(do="end", ok=True, text="")
                return True
            self.keep("told", "\n\n".join(came) or "Go on, or end with DONE.")
        out(do="end", ok=False, text="It did not come to an end in this turn. Write a sentence to have it go on.")
        return True


def main() -> None:
    loop = Loop()
    out(do="session", id="talk")
    while True:
        if not loop.waiting:
            line = sys.stdin.readline()
            if not line:
                return
            said = json.loads(line)
            if "say" not in said:
                continue
            loop.waiting.append(said["say"])
        if not loop.turn():
            return


if __name__ == "__main__":
    main()
