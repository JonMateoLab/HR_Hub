/**
 * The colours of every chart of the portal: ONE hue (the portal's purple) in a dark and a light shade, plus neutral greys when a
 * chart needs more than two series. No red, green or amber in a chart: good and bad are told by the labels and the signs.
 * Hex twins of the tokens (SVG attributes do not resolve rgb(var(--x))).
 */
export const CHART = {
  dark: "#5E46B4", // the main measure (the portal accent)
  light: "#9A8CD6", // the second measure
  pale: "#CFC7EC", // a third step of the same hue
  deep: "#2E2166", // a darker step, for a fourth series
  mid: "#7C6BC9",
  grey: "#71717A", // neutral: canceled, rejected, other
  greyLight: "#A8A8B3",
  ink: "#1A1A1A", // the plan / target / totals
} as const;

/** Talent Acquisition: purple = open, lighter purple = filled, grey = what is not going to be filled. */
export const TA = {
  open: CHART.dark,
  filled: CHART.light, // joiners and filled positions
  committed: CHART.pale, // committed accepts: filled, but not yet started
  frozen: CHART.pale,
  canceled: CHART.greyLight,
  rejected: CHART.grey,
  plan: CHART.ink,
} as const;
