<p align="center"><img src="installer/flare.png" width="120" alt="Flare logo"></p>

# Flare

Free job applications on autopilot. Drop in your master resume, pick companies
(or let it find them), and watch bots apply for you live. A tailored resume goes to every job,
and anything it can't answer truthfully comes to you first.

![Home screen](docs/live.png)

## Download

| Your computer | Get it |
| --- | --- |
| **Windows** 10 or 11 | [Download the zip](https://github.com/jpfunnyb/Flare_Job_Apply/archive/refs/heads/main.zip), then [these steps](#install-windows) |
| **Mac** (Apple chip or Intel) | Nothing to download by hand: [paste one line](#install-mac) |
| **Linux** (64-bit) | [Paste one line](#install-linux) |

Each one brings its own private copy of Python, so there's nothing else to set up.
Separate files for each system are on the [Releases page](https://github.com/jpfunnyb/Flare_Job_Apply/releases).

## Install (Windows)

Upgrading from JobOps? Just run the new installer. It moves your resume, answers and history over to Flare and removes the old JobOps shortcuts.


1. Download and unzip Flare. Right-click the zip, choose **Extract All**, then open the folder.
2. Double-click **Install Flare.bat**.
   - If Windows says "Windows protected your PC", click **More info**, then **Run anyway**.
     That warning appears because the free installer isn't code-signed.
3. Wait 2–4 minutes. Flare opens by itself, and there's a **Flare** icon on your desktop.

You don't need to install Python or anything else. The installer brings a private copy of
Python that won't touch any other Python on the PC, and it needs no admin rights.

To remove Flare, run `%LOCALAPPDATA%\Flare\Uninstall Flare.bat`.

## Install (Mac)

1. Press **Command + Space**, type **Terminal**, press **Return**.
2. Paste this line and press **Return**:

   ```
   curl -fsSL https://raw.githubusercontent.com/jpfunnyb/Flare_Job_Apply/main/mac/install.sh | bash
   ```
3. Wait 2–4 minutes. Flare opens by itself. After that, open **Flare** from Applications like any other app.

It doesn't ask for your password. If you have Google Chrome or Microsoft Edge, Flare uses it. If not, it downloads a browser for the bots.
To update, paste the same line again. Your resume, answers and history stay.

<details><summary>Prefer a file to download?</summary>

Get **Flare-Mac.zip** from the [Releases page](https://github.com/jpfunnyb/Flare_Job_Apply/releases), unzip it and double-click
**Install Flare.command**. This installer is free and not signed with Apple, so macOS blocks it the first time. Go to
**System Settings › Privacy & Security**, scroll down and click **Open Anyway**.
</details>

To remove Flare, run `~/.flare-app/uninstall` in Terminal (add `--all` to erase your data too).

## Install (Linux)

```
curl -fsSL https://raw.githubusercontent.com/jpfunnyb/Flare_Job_Apply/main/linux/install.sh | bash
```

Flare shows up in your app menu, or run `~/.flare-app/flare`. There's also
**Flare-Linux.tar.gz** on the [Releases page](https://github.com/jpfunnyb/Flare_Job_Apply/releases): unpack it and run `./install.sh`.
Remove it with `~/.flare-app/uninstall`.

## First run

A short setup walks you through it:

1. **Your resume.** Drop your most complete resume (PDF or Word).
2. **Your details.** Check the contact info and job titles it read.
3. **AI (optional).** Paste your own Claude API key for smarter matching, employer discovery,
   rewording and short answers. It costs a few cents per job on your key. Everything works
   without it.
4. **Safety.** Three plain-language checkboxes.
5. **Bots.** Pick how many run at once. Flare recommends a number based on your PC.

No resume handy? Press **Skip for now** and add it later. At the end you can take an optional 2-minute
**hands-on tutorial**: a pretend scan with a made-up person, where nothing is sent. You can replay it from Settings.

Flare starts in **practice mode**: bots fill every form but never press Submit. Check a few
practice runs (Applications → open one → screenshot and tailored resume), then switch to live.

## What's inside

| Screen | What it does |
| --- | --- |
| Home | One big Start button, a short to-do list, and what the bots are doing right now |
| My resume | Drop your resume once. Fix anything it read wrong. Pick how it looks |
| Where to apply | Step 1: the job you want. Step 2: paste a company's careers link or type its name |
| Questions | Anything an application asked that Flare didn't know, one question at a time |
| My applications | Every job it looked at, with a picture of the form and the resume it used |
| Settings | Practice mode, speed, daily limit. Everything else is tucked under "Advanced" |

## How it stays honest

- **Tailoring only uses your master resume.** It can reorder, pick and lightly reword bullets.
  Any rewrite that adds a number, tool or name that isn't in your resume is thrown out, and the
  original bullet is used instead.
- **No guessed answers.** Questions are answered from your resume, your standard answers and
  answers you've given before. Anything else goes to the Question inbox. You answer once, and
  every later form reuses it.
- **Jobs you can't get are skipped.** That includes jobs requiring a license you don't list
  (RN, bar admission, CPA, CDL…), a clearance you don't have, or far more experience than you have.

## Safety and privacy

- Everything stays on your computer (`%LOCALAPPDATA%\Flare\data` on Windows, `~/.flare` on Mac and Linux). Your resume and answers
  go only to the job sites you apply to, and to Claude if you add an AI key.
- The dashboard only listens on `127.0.0.1` and needs a per-session secret, so websites can't
  control it.
- Practice mode, a daily cap, random 45–120 second pauses, and a full stop at any captcha are
  all on by default.
- LinkedIn is off by default. Its terms don't allow automation and it can restrict accounts.

## Limits worth knowing

- **Workday** needs an account per employer. Flare creates it with your email and a random
  password (Settings → Employer accounts). Some employers email a verification link first.
  The job then waits until you click it and press Retry.
- **iCIMS** is beta. Those sites vary a lot, and some jobs will need finishing by hand.
- Job sites change their pages. When a form gets stuck, Flare saves the page under
  the `debug` folder there so it can be fixed.

## For developers

Every change is installed and tested on Windows, Mac and Linux by `.github/workflows/test-and-release.yml`.

```
pip install -r requirements.txt
python -m jobops                 # opens the app
python tests/e2e.py              # end-to-end test against fake Greenhouse/Lever/Workday sites
```

No build step: the dashboard is plain HTML/CSS/JS in `jobops/web`. A real `Flare-Setup.exe`
wizard can be built with Inno Setup (`installer/Flare.iss`), or automatically by the GitHub
Action in `.github/workflows`.

MIT licensed. Free forever.
