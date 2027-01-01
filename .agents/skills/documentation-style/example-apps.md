# Example apps

An example section in `docs/examples-guide.md` usually has this content, in this order:

1. One sentence: what the app is, with a link to its file in `src/examples/`.
2. The command that runs it, with its default backend and the other `--backend` values.
3. A table of its screenshots on the web, Qt, and Textual, in this order, from `docs/images/`.
4. A list of what it shows, each feature linked to its section in the user guide or the widget
   pages.

When you add an example, also add its row to the overview table and its entry in the contents
list (`tests/test_docs.py` checks them), and its setup to `docs/screenshots.py` and run
`make screenshots EXAMPLES=<example>`. When the README's quickstart changes, run
`make screenshots EXAMPLES=quickstart`: the script runs the quickstart's code from the README.
When an example changes what it shows, update its section, its row, and its screenshots. The
module docstring of each example is the first source for what it shows: check it against the code.
Do not document an example that is not committed.
