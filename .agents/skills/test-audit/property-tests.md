# Property-based tests (Hypothesis)

A property test checks a rule for inputs that Hypothesis draws, and shrinks a
failing one to the smallest. In this repo, properties found bugs that tests at
100% coverage missed: an empty text sorted before a missing one, a quote in a
download's name, a damaged study, a record's `Decimal` field. Use one where:

- **Two implementations must agree.** `SqliteSource` and `DataFrameSource` keep
  the rows `ListSource` keeps; a large table's rows read after any others are the
  rows a new table reads; a text translated again is the text built in that
  language.
- **A pure rule covers a wide space of inputs.** A round trip (a date shown,
  then read; a cell's shown text edited back; a study saved, then opened), a
  parser (filters, a catalog's placeholders), a cache, or a security check (no
  posted name leads out of the server roots).
- **A state machine has a small model.** A `RuleBasedStateMachine` runs the
  session store's create, look up, drop and expiry in any order, on a fake clock. To
  find the states and the orders to test, see the `state-machines` skill.

Don't use one for rendered widgets or the browser: they are too slow for many
inputs. Don't copy the rule from the code under test: compare with an oracle of
the test's own, such as another implementation, `str.format` itself, or a new
object.

Write it so it can fail:

- **Draw from small pools.** Wide random values rarely make the input that
  fails: draw cells that are often equal, or equal except for their case; a value
  halfway between two steps; a translation made of its text's own pieces. Draw a
  position within the input (`st.integers(0, len(output))`), not past its end.
- **Pin what it found.** Add each input that found a bug with `@example(...)`, or
  as a row of a parametrized test, so every run and CI try it. Pin a state
  machine's sequence in an example-based test.
- **Discard only for the reason the test expects.** Call `reject()` for that one
  refusal (check its message); let any other error fail the test. A CSV test that
  discarded every `RefusedError` hid the very bug it was written to catch.
- **Build once, draw many.** A function-scoped fixture doesn't run again for each
  input: build the app or the client in the test, then nest the `@given` function
  in it and call it. A cheap property may take `@settings(max_examples=...)` above
  100; say why in a comment.
- **Know the runner.** `tests/conftest.py` removes the time limit of each input.
  On CI (`CI` set), Hypothesis's `ci` profile tries the same inputs on each run:
  a property misses there what its fixed inputs miss. Keep a Python version's
  difference out of the expectations: Python before 3.12 writes a lone `"\r"`
  unquoted in CSV lines ending with `"\n"`, so the test writes such lines quoted.
