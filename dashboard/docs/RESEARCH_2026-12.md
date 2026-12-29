# Research, December 2026: what would someone pay for?

The question: free sites already show rates, oil, the dollar, earnings dates and charts. Making them
slightly easier to find is not worth $20 a month. What is?

Rules: every idea got a pass mark written down before its test ran. All tests used real daily prices of
today's S&P 500 members, so companies that failed or left the index are missing from every one of them.
Code and raw results: branch `research/ripple` (never merged).

## What failed

| Idea | Result |
|---|---|
| One company's earnings move another company's stock | 573 links on real dates, about 590 on made-up dates. Nothing there |
| The same, counting only moves in the same direction | 70–73% right on real dates, 64–68% on made-up ones |
| Early reporters foretell later ones | 50–51%, a coin flip |
| Odds a stock falls 20% or 30% | Backwards in 2020 |
| Odds a whole account falls 10% or 20% | Failed |
| Will a stock 30% off its high beat the market? | Near a coin flip |
| Choosing the trade by the worst past crash | Beat "sell the biggest holding" in only 6 of 15 tries |
| A matching stock as the tax stand-in | 15 of 23; a sector fund did better |
| Tax losses with permanent swaps | 2.4 times December's losses, but cost 1.06% against a 1% limit |

Dropped after reading, not testing: 10-K change alerts (about ten tools exist, and an independent
replication found the effect gone), fund overlap checkers, supplier maps.

## What passed

**Year-round tax losses, sector fund as stand-in, back after 31 days. Built: `/taxes`.**
Each week, sell any holding 10% and $300 under cost, hold its sector's fund, buy it back after 31 days.
Net of the gains that creates, with 0.05% cost a side, 300 random 10-stock accounts a year, 2016–2026:

| | All year | December only |
|---|---|---|
| Net losses per $100,000, a year | $8,736 | $4,208 |
| Years ahead | 11 of 11 | |
| Same, holdings bought three years earlier | $4,048 | $2,383 |

Cost: accounts ended 0.49% behind simply holding, on average (limit set beforehand: 1%). One in ten ended
3.3% or more behind, one in ten 2.4% or more ahead. About 7.6 swaps a year.

It is not a new idea. HarvestIY sells alerts for $190–390 a year, and Interactive Brokers and Fidelity have
tools. What we add is the whole loop (swap, fund, day to go back, reminder), the published test, and the rest of Pro.
Much of the saving is tax put off, not cancelled.

**Not built yet**

- Selling the holding that adds most to the account's swings cut the next half-year's worst drop in 23 of 23
  tries against selling the biggest holding (1.53 points against 1.28). It gave up slightly more return.
- Moving that money to the fund that lowers the swings most also worked, 23 of 23, and lost less return than cash in 16.
- Measured co-movement ranked next half-year's risk better than counting sectors in 16 of 19.

The crash test still chooses its trades by the crash itself, which is what the reader's limit is about. The first
line above is a candidate for a "steadier account" trade.
