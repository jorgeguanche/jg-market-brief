# jg-market-brief

Daily market figures for [jorgeguanche.com](https://jorgeguanche.com): single-family homes in eight southwest Miami-Dade neighborhoods.

- `brief.json` is rebuilt every morning. It holds counts and medians only, never an address.
- `tools/public_brief.py` builds it and holds the rules: how a market label is set, when a figure is flagged as a small sample, and what is left out.

Source: MLS data through the Compass app. Mortgage rate: Freddie Mac weekly average.
The figures describe the market, not the value of any one home.
