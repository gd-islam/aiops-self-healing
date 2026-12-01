# Start here: guide for the second team member

This guide takes you from nothing to a working system on your own machine, then shows you how to
try the demo, edit your part of the report and push your changes. Follow the steps in order.
Every command is copy-paste. Lines starting with `#` are comments, you don't type them.

Time needed: about 1 hour, most of it waiting for the install (model download ~2 GB).

---

## Already cloned before 1 December, 15:30? Clone again

The project history on GitHub was rewritten on 1 December 2026 (same code, new commit IDs). If
you cloned before that, your copy has the old history and your next push would bring it back.
Delete your folder and clone again (save any file you changed first):

```bash
cd ~
rm -rf aiops-self-healing
git clone git@github.com:gd-islam/aiops-self-healing.git
```

Note: GitHub can take a little while to update the contributors list.

---

## Where the project stands (1 December 2026): about 93 %

| Part | Weight | Done | What's left |
|---|---|---|---|
| Parts A–J answers | 80 pts | 98 % | All questions answered with measured proof. Reread them so you can explain them in your own words. |
| Report: cover, intro, conclusion, appendices | – | 90 % | 8 `[EDIT:]` spots: cover page and the Lessons learned paragraphs. |
| D2 repository + README | 10 pts (shared) | 100 % | Done. |
| D3 test evidence | – | 90 % | Logs and CSVs are done. The 2 `.jsonl` logs get copied when the zip is built; screenshots are optional. |
| D4 demo | 10 pts | 85 % | Script and run sheet ready, all 4 scenarios rehearsed. Left: a full timed rehearsal together, and both of us able to explain the code. |
| D5 contribution notes | required | 10 % | Template only, 12 `[EDIT:]` spots. Only we know who did what. |
| Final zip | required | 50 % | The script works. Rebuild after the edits with `./tools/make-submission.sh <team#>`. |

Weighted by points, the graded work is about 95 % done. Counting the required but ungraded
deliverables (D5 and the zip), the whole project is about 93 %.

**What gets us to 100 %:**
1. Fill in the 20 `[EDIT:]` spots: Islam does `docs/REPORT.md`, you do `docs/CONTRIBUTIONS.md` (Step 7).
2. Commit and push (Step 8), then Islam rebuilds the zip.
3. One full demo rehearsal together, with a stopwatch (`docs/DEMO.md`).

---

## Step 0 — What you need

- A machine or VM with **Ubuntu 26.04** (Server or Desktop). **Not a shared machine**: the tests
  break things on purpose (DNS, disk, services).
  - If you use a VM (VirtualBox, VMware…): **4 CPUs, 8 GB RAM (16 GB better), 40 GB disk**.
- An internet connection.
- A **GitHub account**. Send your GitHub username to Islam so he can add you to the repository.
- Your user must be able to use `sudo` (type `sudo true`: if it asks your password and returns
  without error, it's OK).

---

## Step 1 — Accept the GitHub invitation

Islam adds you as a collaborator (on GitHub: repository → **Settings** → **Collaborators** →
**Add people**). You get an email from GitHub. Click **Accept invitation**.
Without this you can clone (if the repo is public) but you **cannot push**.

---

## Step 2 — Set up Git on your machine (only once)

Open a terminal (Ctrl+Alt+T).

```bash
sudo apt-get update
sudo apt-get install -y git
git config --global user.name  "Your Name"
git config --global user.email "the-email-of-your-github-account@example.com"
```

Now create an **SSH key** so GitHub knows it's you when you push:

```bash
ssh-keygen -t ed25519 -C "your-github-email@example.com"
# press Enter 3 times (default file, no passphrase is OK for this project)
cat ~/.ssh/id_ed25519.pub
```

Copy the whole line that `cat` prints (it starts with `ssh-ed25519`). Then on GitHub:
your photo (top right) → **Settings** → **SSH and GPG keys** → **New SSH key** → paste → **Add SSH key**.

Test it:

```bash
ssh -T git@github.com
# type "yes" the first time. Expected: "Hi <your-name>! You've successfully authenticated..."
```

---

## Step 3 — Download the project

```bash
cd ~
git clone git@github.com:gd-islam/aiops-self-healing.git
cd aiops-self-healing
ls
```

You should see `README.md`, `install.sh`, `agent/`, `host/`, `docs/`, `tests/`, `tools/`…

> **From now on, every command in this guide is run inside `~/aiops-self-healing`.**
> If you open a new terminal, first type `cd ~/aiops-self-healing`.

---

## Step 4 — Install the system

```bash
sudo MODEL=qwen2.5:3b ./install.sh
```

- We use the **3B model** because all the numbers in the report were measured with it, and it is
  2× faster than the 7B on a CPU.
- It takes **10–30 minutes**. It installs LXD, Ollama, the model, the actuator, creates the 4
  containers and starts the agents. It is safe to run again if something fails halfway.

At the end, check:

```bash
lxc list aiops-
```

Expected: 4 lines `aiops-disk`, `aiops-network`, `aiops-security`, `aiops-shutdown`, all **RUNNING**
with an IP `10.10.10.x`. (If `lxc` says "permission denied", use `sudo lxc list aiops-`, or log out
and log in again.)

---

## Step 5 — Check that everything works

```bash
sudo ./tests/inject.sh demo check
```

The last line must be **READY**. If not, read the lines above it: each one says what is down.

Watch the agents live (open a **second terminal**, `cd ~/aiops-self-healing`):

```bash
aiops-feed
```

It prints every notification of the 4 agents. Leave it open. Ctrl+C to quit.

---

## Step 6 — Try the demo

Read **`docs/DEMO.md`** first (the 15-minute run sheet). Then, in the first terminal, run the 4
scenarios **one at a time** (wait for the end of each one, press Enter to roll it back, then the next):

```bash
sudo ./tests/inject.sh demo T07    # network: DNS stopped -> restarted          (~10 s)
sudo ./tests/inject.sh demo T01    # shutdown: broken service -> restart -> CRIT (~100 s)
sudo ./tests/inject.sh demo T05    # disk: apt cache full -> apt_clean           (~15 s)
sudo ./tests/inject.sh demo T10    # security: brute force -> ban_ip             (~50 s)
```

Rules:
- **Never run two scenarios at the same time** (the script refuses anyway).
- **T10 can run only once every 16 minutes** (the script tells you when it's allowed again).
- If something stays broken (for example after Ctrl+C): `sudo ./tests/inject.sh rollback T07`
  (use the ID you ran).

Then also try the autostart: `sudo reboot`, log in, `cd ~/aiops-self-healing`,
`sudo ./tests/inject.sh demo boot` → the 4 containers came back by themselves.

**To understand how it works** (you'll be asked to explain any line during the demo):
read `docs/GUIDE.md` (sections 1–8 and 11), then `agent/agent.py` (`main()`) and
`host/aiops-actuator.py`.

---

## Step 7 — Edit your part

Open the files with any text editor (`gedit`, VS Code, `nano`…).

1. **`docs/CONTRIBUTIONS.md`**: your page (student 2): what you designed, coded, tested.
2. **`docs/REPORT.md`**: read it all. Check the cover page (team, names, date) and the
   "Lessons learned" in the Conclusion.

Every place still to write is marked **`[EDIT: ...]`**. Replace the whole thing, brackets
included, with your own text. To find them:

```bash
grep -n "\[EDIT:" docs/REPORT.md docs/CONTRIBUTIONS.md
```

**Agree with Islam who edits which file** (for example: you edit `CONTRIBUTIONS.md`, he edits
`REPORT.md`). Two people editing the same lines at the same time creates a conflict (see Step 9).

To see the PDF (optional, needs 2 packages once):

```bash
sudo apt-get install -y python3-markdown-it libreoffice-writer
python3 tools/export-report.py REPORT          # -> docs/REPORT.pdf
python3 tools/export-report.py CONTRIBUTIONS   # -> docs/CONTRIBUTIONS.pdf
```

The `[EDIT:]` places are yellow in the PDF.

---

## Step 8 — Save and send your changes (push)

Do this **every time** you finish a piece of work:

```bash
git pull                     # 1. get Islam's latest changes FIRST
git status                   # 2. see what you changed (red = modified)
git add -A                   # 3. select all your changes
git commit -m "Contributions: my page"   # 4. save them with a short message
git push                     # 5. send them to GitHub
```

Check on GitHub (the repository page) that your commit appears at the top.

**Before you start working each day: `git pull`.**

---

## Step 9 — If something goes wrong

| Message | What to do |
|---|---|
| `Permission denied (publickey)` | Step 2: the SSH key is not added on GitHub, or you copied it wrong. |
| `ERROR: Permission to gd-islam/... denied` / `403` | You didn't accept the invitation (Step 1). |
| `git push` says `rejected ... fetch first` | Islam pushed in the meantime. Run `git pull`, then `git push` again. |
| `CONFLICT (content): Merge conflict in docs/X.md` | You both changed the same lines. Open `docs/X.md`, find the lines between `<<<<<<<` and `>>>>>>>`, keep the right text, delete the 3 marker lines (`<<<<<<<`, `=======`, `>>>>>>>`). Then `git add -A && git commit -m "Merge" && git push`. If you're lost: `git merge --abort` and call Islam. |
| `install.sh` stops with an error | Run it again (it's safe). If it still fails, send the last 20 lines to Islam. |
| Containers have no internet (Docker installed) | `sudo ./install.sh` again. |
| `demo check` says `NOT READY` | Read which line is down. `sudo systemctl restart ollama aiops-actuator` fixes most cases. |
| The agent answers very slowly | First call loads the model (~20 s). Run `demo check` first: it preloads it. |

To remove everything from your machine at the end: `sudo ./uninstall.sh`.
