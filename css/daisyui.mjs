/* daisyUI's plugin for `app.css`, with the rules changed that make Chromium compute the style of
   the whole page, or of all that is in a parent, again each time an element comes or goes.

   Chromium keeps one list, for all the `:has()` rules of a page, of what to restyle when such a
   rule can apply to other elements. A rule adds to it the names that follow its `:has()`: a
   class, a tag, an attribute. One whose `:has()` is followed by no name, such as `> :nth-child(2)`,
   or by `::placeholder`, even after a name, adds everything, for all the others too. It keeps
   another such list for the elements that follow one added or removed: a rule such as
   `li + ::before` adds to it all that is in the parent, whatever the element.

   A rule written over daisyUI's would leave it in the page: they are changed here instead.
   `tests/test_stylesheet.py` finds such a rule in the built file. */
import daisyui from "./vendor/daisyui.mjs";

const PLACEHOLDERS = "&::placeholder, ::placeholder";
/** a frame around a disabled field, such as `.input:has( > input[disabled])` */
const AROUND_DISABLED = /:has\( > (\w+\[disabled\])\)/;

/** The rules of `rules` for the placeholders, or all the others. */
const pick = (rules, ofPlaceholders) => {
  if (Array.isArray(rules)) return rules.map((item) => pick(item, ofPlaceholders));
  return Object.fromEntries(
    Object.entries(rules).flatMap(([key, value]) => {
      if (key.startsWith("@")) return [[key, pick(value, ofPlaceholders)]];
      return (key === PLACEHOLDERS) === ofPlaceholders ? [[key, value]] : [];
    }),
  );
};

/** `rules` with the separator of the breadcrumbs, between two `li`, drawn in a `li` by name. */
const withNamedSeparator = (rules) => {
  if (Array.isArray(rules)) return rules.map(withNamedSeparator);
  if (typeof rules !== "object") return rules;
  return Object.fromEntries(
    Object.entries(rules).map(([key, value]) => [
      key.replace("& + *:before", "& + :where(li):before"),
      withNamedSeparator(value),
    ]),
  );
};

const withoutPageRestyles = (styles) =>
  Object.fromEntries(
    Object.entries(styles).flatMap(([selector, rules]) => {
      // the icons in a toggle: the web backend's is an `input`, which holds none
      if (selector.startsWith(".toggle:has(:checked) > ")) return [];
      if (selector.startsWith(".breadcrumbs > ")) return [[selector, withNamedSeparator(rules)]];
      if (!AROUND_DISABLED.test(selector) || !JSON.stringify(rules).includes(PLACEHOLDERS)) {
        return [[selector, rules]];
      }
      // the placeholder of the disabled field itself, `.input > input[disabled]`: the same
      // look, as specific as daisyUI's
      return [
        [selector, pick(rules, false)],
        [selector.replace(AROUND_DISABLED, " > $1"), pick(rules, true)],
      ];
    }),
  );

const plugin = (options) => {
  const { handler, config } = daisyui(options);
  return {
    config,
    handler: (api) =>
      handler({
        ...api,
        addComponents: (styles) => api.addComponents(withoutPageRestyles(styles)),
      }),
  };
};
// what Tailwind reads to give the plugin its options, as daisyUI's own `withOptions` sets it
plugin.__isOptionsFunction = true;

export default plugin;
