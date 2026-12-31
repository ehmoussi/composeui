# Code examples

`tests/test_docs.py` runs each Python block that defines every name it uses. It runs the block
under a name other than `"__main__"`: put `run(...)` under `if __name__ == "__main__":`, so that
it starts no backend in the test. A block that defines `test_` functions runs under pytest.

- **Make each example run.** Prefer a complete example to a fragment. A fragment reads names
  that the page defines elsewhere: a test checks its imports, but no test runs it. Before you
  commit a fragment, run it in the scratchpad with the code that it needs.
- **Define every name in an example that defines a view.** A reader copies it whole, so define its
  child views and its records too, in a few lines (`tests/test_docs.py` checks it). In a short
  example that changes a view, say what a name stands for when the text doesn't, such as
  "Here, `table` is a `TableView`".
- **Run what the text says, not only the definitions.** An example that only defines views
  checks only that they build: no callback runs. When the text says what a click or a callback
  does, run it. Build the main view with `Application(build_main_view=...)`, emit the signal,
  and read the views.
- **Show a result as a literal at the end of its line.** Write it as a Python literal in a
  comment, such as `counts = histogram(samples, edges)  # (1, 3)` or
  `print(names)  # ['Ada']`. Text can follow a colon and a space:
  `scale.color(None)  # None: no color`. In a complete example, the test checks it: the `repr`
  of the value equals the literal's, and the text that `print` shows equals the comment.
- **Put each result where the test reads it.** The test reads a result on a top-level line only:
  an expression, a `print` of one value, or an assignment `name = value`. For a statement on
  several lines, it reads the comment of the last line. It fails on a result anywhere else, such
  as in a `with` block, and on a result in an example with `test_` functions.
- **Use an `assert` for the other results:** in a test example, for a result too long for its
  line, for a string that `print` shows, and for a value whose `repr` is not a literal.
- **Put no colon after a value that starts an explanation.** The test reads
  `# 0: the first row` as a result. Write `# 0 for the first row` instead.
