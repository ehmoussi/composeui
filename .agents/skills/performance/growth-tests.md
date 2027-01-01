# Growth tests

"Test" in [the skill](SKILL.md#test) says what `growth` (`tests/growth.py`) measures, and which
ratio to assert. These rules keep such a test from failing at random.

- **Runs that the other tests disturb alike.** The other tests' workers interrupt a long run
  more often than a short one, and their load changes from one moment to the next. `growth`
  handles both: don't time the work in a loop of your own. Each timed run calls the work as
  many times as makes it as long as the other size's run, and about 0.2 s or more, much longer than
  the time that another program holds the CPU. The ratio is the median of 7 pairs, a run of
  each size one after the other. Before, it was the ratio of each size's shortest run: a run of
  100 ms could escape the other workers while none of 400 ms did, and work that grows with its
  rows gave 6.5, not 4.
- **The same work in each run.** Prepare, before the first call, the state that each call
  leaves: a first call that finds less to do is shorter than the others, and `growth` sets
  the number of calls of each run from the first ones. A select-all test whose first run
  found no row selected cleared no checks: once another worker slowed one size's first run,
  the test measured a ratio of 8 for work that grows with the rows.
- **A limit far from the new code's ratio.** Measure the new code's ratios idle and with the
  machine loaded: start one Python loop per CPU and half as many more, beside the test. Keep
  its highest ratio about 1.5 times below the limit: that margin keeps the test from failing
  at random. The old code's ratio, idle, must be past the limit by 1.2 times or more: if not,
  time a larger size, or `factor=16`, where the gap widens. The Textual select-all test gives
  up to 6.2 on a loaded CI machine, its old code 12.9 idle: its limit is 9.
- **A flaky growth test, reproduced.** Run the test beside a process that takes its CPU in
  bursts: `taskset` pins both to one CPU, the process at `nice -n -15`. It spins for a burst,
  then sleeps a random gap. Make the gap longer than a small run and shorter than half a large
  one: the small runs then escape the bursts, and the large runs meet two. Show that the test
  fails there, and that the fix passes in the same condition.
