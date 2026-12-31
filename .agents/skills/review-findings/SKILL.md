---
name: review-findings
description: "Use before reporting a change of ComposeUI as done, to review the branch's whole diff with subagents, and each time you or a subagent find a defect, a limitation or a slowness, also one that has nothing to do with the work: says whether to fix it now or propose an issue, and how to write and label the issue."
---

# Review and Findings

## Review the branch

Before you report the work done, start subagents to review the branch's whole diff
(`git diff origin/main...`), not only the last step. Give each subagent the diff and its
task, not your conclusions, so that it does not only confirm them:

- **One subagent per skill that applies,** except `documentation-style`, `review-findings` and
  `pull-request`. A skill applies
  when the diff changes what its description names, such as `state-machines` for a job or a
  timer, or `web-security` for a route. Skip the others, even on a large diff.
- **One subagent for the documentation, also when the diff changes no documentation.** It
  searches `README.md`, `docs/`, the docstrings, `docs/_site/llms.txt`,
  `docs/_site/skills/composeui/SKILL.md`, `CHANGELOG.md`, `ROADMAP.md`, `AGENTS.md`
  and `.agents/skills/` for each name and behavior that the diff changes. It reports the text
  that no longer matches the code. It applies the `documentation-style` skill to the text
  that it reads.
- Check each finding yourself, in the code: a subagent can be wrong. Reject one only when it is
  false. Then handle it as "Handle a finding" says.
- Review at most twice. The first review reads the whole diff. Start the second one only when a fix
  changes behavior or adds code. It reads those fixes only, with the subagents whose skill they
  concern. After it, check your fixes yourself. Start a subagent again only for the fix of a finding
  that is severe or not rare.
- Report which subagents ran, what you fixed, which findings you rejected as false, with the reason,
  and which ones you propose as an issue.

## Handle a finding

A finding is a defect, a limitation or a slowness that you or a subagent found, also when your work
has nothing to do with it. On the web, a gap in speed with an app made with FastAPI and React is
one too.

- **Fix it** when the fix is small. Fix it too when your change made the problem or made it worse,
  unless the problem is both rare and not severe. A fix is small when it changes a few lines, in a
  file that the change already touches, without a change of the API. The fix of a problem that was
  there before gets a commit of its own. Ask the user first only when the fix has a tradeoff, such
  as a change of the API, a behavior lost or something else made slower, when something prevents it,
  or when another rule or a skill says to propose it first.
- **Else propose an issue,** with your advice. The user decides.
- **Rare** means that real use needs several coincidences to meet it, such as two clicks 5 ms apart
  while the network fails, or that you found no real use that meets it. One credible situation, such
  as a network that fails or a large table, is not rare. Nor is a broken rule of `AGENTS.md` or of a
  skill, a text that no longer matches the code, or a test that fails by chance: CI runs it each
  time. When you hesitate, it is not rare.
- **Severe** means lost data, a security hole, a wrong result that nothing signals, or an app that
  stops or stays blocked.
- **Only suspected:** check it. When the check is long and the problem isn't in your change, propose
  an issue that says what to check. Don't change code before the check.
- Ask at once when the answer can change the design. Keep the other questions, and the issues to
  open, for one list, after the last review and before the full test run. Open the issues once the
  user agrees.
- Never open an issue for a security hole: issues are public. Tell the user only.

## Label an issue

An issue for a finding holds what a user does to meet it, its likelihood and severity, its cause in
the code and what a fix needs. Search the open issues and "Known problems" in `ROADMAP.md` first.
When the problem is already there, propose what to add, and open nothing. Give an issue these
labels:

- **Its kind:** `bug`, `enhancement`, `performance`, `documentation` or `tests`.
- **Its part:** one or more of `core`, `qt`, `textual` and `web`.
- **Its likelihood:** `common` when normal use meets it, `occasional` when it needs a particular but
  credible situation, such as a network that fails, or `rare`.
- **Its severity:** `severe`, or no label.
- **Its origin:** `found in review`, for one that an agent found and no user reported.
