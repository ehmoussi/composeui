# Runs on another machine

**What this page describes needs an additional dependency: the package `composeui-hpc`.** No extra
of ComposeUI installs it.

[ComposeUI HPC](https://ehmoussi.github.io/composeui-hpc/) runs a long computation, such as a finite
element solve, apart from your app. The *machine* that runs it is a Linux server, over SSH, or your
own computer. The user can close the app during the run. When they open their
[study](core-concepts.md#studies) again, the app finds the run, still running or ended.

This page is a summary. The
[documentation of ComposeUI HPC](https://ehmoussi.github.io/composeui-hpc/) explains each step, with
the code.

## Install ComposeUI HPC

Install the package with the extra of the backend that your app uses:

```bash
pip install "composeui-hpc[web]"     # or: uv add "composeui-hpc[web]"
```

The extras `web`, `pyside6` and `tui` have the names of ComposeUI's own, and install ComposeUI with
the same backend. For several backends, give several extras, such as `composeui-hpc[web,pyside6]`.

Each version of ComposeUI HPC works with one minor version of ComposeUI: version 0.2 needs
ComposeUI 0.7. So the command can install an older ComposeUI than the latest one. In a project that
needs a newer ComposeUI, wait for the version of ComposeUI HPC that follows it.

## When to use ComposeUI HPC

| Your computation | Use | When the app closes |
| --- | --- | --- |
| A Python function, on the app's machine | [`job.call_in_process`](threads.md#call-a-function-in-another-process) | The computation stops |
| A program, on the app's machine | [`job.run_program`](threads.md#run-an-external-program) | The program stops |
| A program, on a server or on your computer, that must outlive the app | ComposeUI HPC | The run goes on |

The first two need no other package. Prefer them for a computation that the user waits for.

## How a run works

The app layer of ComposeUI HPC, `composeui_hpc.app`, does these steps in ComposeUI jobs. Your code
connects it to your views:

1. **The app sends the case folder,** the folder of the input files. ComposeUI HPC copies it to a
   folder of the run, on the machine.
2. **The run starts apart from the app.** It waits until the cores that it asks for are free, then
   runs the command.
3. **The app follows it.** It checks the state of the run, and shows its log as it grows.
4. **The user can close the app** once the run has started. A run that still waits for its cores
   starts only while the app is open.
5. **The app finds the run again.** The user opens the study, which holds the IDs of its runs.
6. **The results come back** into the case folder when the run ends, or at the next opening. When
   they are big, the user chooses the files.

## The views of ComposeUI HPC

ComposeUI HPC has views for these steps, which you put in your main view as any other view. They
work on Qt, Textual and the web:

- **The runs:** a table with the state of each run, its log, its details, and its files.
- **The questions before a run or a transfer:** the machine, the cores and the memory, a preview of
  what runs, and the results to retrieve.
- **The machines:** a screen to add and change them, and "Test connection", which checks that a
  machine has what a run needs.

<!-- a copy of docs/images/runs-web.png of composeui-hpc 0.2.0: `make screenshots` doesn't make it -->

![A table of six runs with their states, and the log of the run that goes on, on the web](../images/remote-runs-web.png)

## Requirements and limits

- **The server** runs Linux, with `python3` and the usual tools. You install nothing of
  ComposeUI HPC there. The SSH login uses a key, and asks for no password.
- **Your own computer** can run the computations under Linux or Windows, not under macOS. Under
  Windows, a run ends when you sign out or restart.
- **To retrieve results,** the app needs Python 3.9.17, 3.10.12, 3.11.4, or a later version of
  each, or Python 3.12 or newer.
- **The cores are shared between your own runs only.** ComposeUI HPC doesn't see the computations of
  the other people who use the server.
- **SLURM and the other schedulers are not supported yet.** On a cluster that asks you to submit
  your jobs to a scheduler, don't start runs with ComposeUI HPC.
- **It is pre-alpha,** as ComposeUI is: its API can change in any release.

## Next steps

- [Getting started](https://ehmoussi.github.io/composeui-hpc/getting-started.html): a first run from
  a script, on your computer and then on a server.
- [In a ComposeUI app](https://ehmoussi.github.io/composeui-hpc/user-guide/app.html): a minimal app
  to copy, then each task, such as canceling a run.
- [The views](https://ehmoussi.github.io/composeui-hpc/user-guide/app-views.html): each view, with
  its screenshots on the three backends.
