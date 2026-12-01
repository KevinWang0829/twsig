# Anomaly decay, the small investor's durable edge, and Taiwan benchmark base rates

Notes compiled 2026-11-24. Conventions used throughout:
- **[US]**, **[INTL]**, **[TW]** tags mark which market the evidence comes from.
- "Computed" = my own arithmetic on a primary data series (source and date range given). Everything else is quoted or paraphrased from the cited document.
- "Snippet-level" = I only saw a search-result excerpt, not the full page (page blocked or not fetched). Treat with more caution.
- Practitioner / media / non-peer-reviewed sources are labelled as such.

---

## 1. Anomaly decay: how fast do published return patterns disappear, and is it different outside the US?

### Takeaway
In the US, the average published long-short anomaly loses roughly a quarter to a third of its return out-of-sample and roughly 60% after publication, but does not go to zero before costs; after realistic trading costs the average published US anomaly nets only a few basis points a month. Outside the US (including Taiwan) there is no reliable post-publication decay at all, so "published = arbitraged away" is a US large/liquid-stock result, not a universal law. The Taiwan-specific catch is that average anomaly returns in Taiwan were small to begin with.

### Cited Findings

**McLean & Pontiff (2016, Journal of Finance) [US]**
- 97 cross-sectional predictors. "Portfolio returns are 26% lower out-of-sample and 58% lower post-publication. The out-of-sample decline is an upper bound estimate of data mining effects. We estimate a 32% (58%–26%) lower return from publication-informed trading." — [McLean & Pontiff 2016, JF 71(1)](https://www.gwern.net/doc/economics/2016-mclean.pdf)
- Levels: average in-sample long-short return is 0.582% per month (58.2 bps); post-publication the average predictor is 33.7 bps/month lower. Decay is not instant: returns are >20 bps lower in the post-sample/pre-publication period and the first two years after publication, then 40.8 bps lower in year 3, 43.3 bps in year 4, 20.5 bps in year 5, and on average 33.9 bps lower after year 5. — [McLean & Pontiff 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf)
- The authors "can reject the hypothesis that return predictability disappears entirely" and also reject that it does not change. — [McLean & Pontiff 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf)
- Decay is larger for predictors with higher in-sample returns and higher in-sample t-stats, and larger for predictors "that can be constructed with only price and trading data" (i.e. weak-form / technical-type signals decay most). — [McLean & Pontiff 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf)
- After publication: trading volume in predictor-portfolio stocks rises, the short-interest gap between short and long legs widens, and published-predictor portfolios become more correlated with other published predictors. — [McLean & Pontiff 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf)

**Jacobs & Müller (2020, Journal of Financial Economics) [US vs INTL, includes Taiwan]**
- 241 anomalies, 39 stock markets, >2 million anomaly country-months: "the United States is the only country with a reliable post-publication decline in long-short returns"; conclusion: "barriers to arbitrage trading can create segmented markets and ... anomalies tend to represent mispricing instead of data mining." — [Jacobs & Müller 2020, JFE 135](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [US] pooled long-short returns: equal-weighted 74 bps/month in-sample → 47 bps post-sample → 29 bps post-publication; value-weighted 49 → 31 → 16 bps. Regression estimates: −38% post-sample and −62% post-publication (EW); −37% and −66% (VW). — [Jacobs & Müller 2020](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [INTL] "no clear difference emerges between in-sample, post-sample, and post-publication periods." International EW (VW) returns: 37–48 bps (25–38 bps) in-sample; 44–60 bps (24–43 bps) post-sample; 42–56 bps (20–37 bps) post-publication — i.e. post-publication international returns are *larger* than the US's 29 bps (16 bps). Across 16 international specifications the post-publication dummy ranges from about −5 to +15 bps/month. — [Jacobs & Müller 2020](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [INTL] The US/non-US gap is not just a small-cap artifact: for firms larger than the NYSE median, the US post-publication drop is 20.6 bps (a 66% decline from a 31 bps in-sample mean) versus −5 bps (pooled) / +5 bps (composite) in G7+Australia. — [Jacobs & Müller 2020](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [TW] Taiwan row, Table 1: classified EM; sample starts 1987; 187 anomalies; 49,685 anomaly-months; 2,097 firms; average unconditional long-short anomaly return 0.288%/month equal-weighted (t = 4.26) and 0.178%/month value-weighted (t = 2.41). For comparison in the same table: South Korea 0.548 / 0.395, Japan 0.219 / 0.188, China 0.215 / 0.170, Hong Kong 0.289 / 0.270. — [Jacobs & Müller 2020, Table 1](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [TW] Taiwan row, Table 3 (change vs in-sample, % per month): EW post-sample +0.284 (t = 2.38), EW post-publication +0.331 (t = 2.36), VW post-sample +0.297 (t = 2.31), VW post-publication +0.330 (t = 2.12). That is, in Taiwan anomaly returns were statistically *higher*, not lower, after the original sample and after publication. — [Jacobs & Müller 2020, Table 3](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- Only China (value-weighted) has a significantly negative post-publication coefficient among non-US markets; only Hong Kong and Mexico have (partly) significant negative post-sample coefficients. — [Jacobs & Müller 2020](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)

**Hou, Xue & Zhang (2020, Review of Financial Studies), "Replicating Anomalies" [US]**
- With microcaps mitigated via NYSE breakpoints and value-weighted returns, 65% of 452 anomalies fail the |t| ≥ 1.96 hurdle (96% of the trading-frictions category); with a multiple-testing hurdle of 2.78 the failure rate is 82%. — [RFS 33(5) abstract via IDEAS](https://ideas.repec.org/a/oup/rfinst/v33y2020i5p2019-2133..html); working paper at [NBER w23394](https://www.nber.org/papers/w23394)
- The paper's own explanation is microcaps, which are only about 3% of total market equity. — [NBER w23394](https://www.nber.org/papers/w23394)
- Even letting microcaps "run amok" (NYSE-Amex-NASDAQ breakpoints, equal weights), HXZ report a 43.1% failure rate (quoted in Chen & Zimmermann). — [Chen & Zimmermann, FEDS 2021-037](https://www.federalreserve.gov/econres/feds/files/2021-037pap.pdf)

**Chen & Zimmermann (2022, Critical Finance Review), "Open Source Cross-Sectional Asset Pricing" [US]**
- 319 characteristics. For the 161 that were clearly significant in the original papers, 98% of reproduced long-short portfolios have t > 1.96; regression of reproduced on original t-stats has slope 0.90, R² 83%. — [FEDS 2021-037](https://www.federalreserve.gov/econres/feds/files/2021-037pap.pdf)
- Reconciliation with HXZ: HXZ's 452 "anomalies" derive from 240 characteristics (212 are just different rebalancing frequencies) and only 118 of the 240 showed clear long-short significance originally; 117 of those 118 reproduce with t > 1.96 (the other is 1.93). Much of HXZ's "failure" is misclassification plus value-weighting. — [FEDS 2021-037](https://www.federalreserve.gov/econres/feds/files/2021-037pap.pdf)
- On decay: "Like MP, we find that returns decay post-publication but remain positive, and that this decay is stronger for predictors that are stronger in-sample"; results hold for predictors not in MP's sample. — [FEDS 2021-037](https://www.federalreserve.gov/econres/feds/files/2021-037pap.pdf)
- Critical caveat stated by the authors: these results "do not account for trading costs. Indeed, Chen and Velikov (2019) find that the remaining predictability is eliminated by effective bid-ask spreads." — [FEDS 2021-037](https://www.federalreserve.gov/econres/feds/files/2021-037pap.pdf)

**Chen & Velikov (2023, JFQA), "Zeroing in on the Expected Returns of Anomalies" [US]**
- After trading costs and post-publication effects, the average anomaly's net expected return is about 4 bps per month; the strongest anomalies net at best ~10 bps after controlling for data mining; methods that combine anomalies net around 20 bps (204 anomalies in the published version). Earlier working-paper versions reported 8–13 bps. — [JFQA 58(3)](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/zeroing-in-on-the-expected-returns-of-anomalies/945133D5A3ECEEAF466AEE91551FD225); [FEDS 2020-039](https://www.federalreserve.gov/econres/feds/files/2020039pap.pdf) (snippet-level for the exact bps figures)

**Harvey, Liu & Zhu (2016, RFS), "...and the Cross-Section of Expected Returns" [US]**
- Given the extent of data mining, the usual t > 2.0 cutoff makes no sense for a newly discovered factor; a new factor should clear t > 3.0. At least 316 factors had been tested. — [NBER w20592](https://www.nber.org/papers/w20592); factor count restated in [Harvey & Liu, "Backtesting", JPM 2015](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF)

**Taiwan-specific pattern evidence [TW]** (snippet-level, abstracts only)
- Evidence on price momentum in Taiwan is mixed and period-dependent: Du, Huang & Liao (2009, Journal of Economics and Business) ask "Why is there no momentum in the Taiwan stock market?"; other studies find short-run reversal rather than momentum, reversal in Jan–Feb and momentum in Mar–Dec, or momentum driven by the long leg over 1993–2025. — [Fu & Wood, "Momentum in Taiwan: seasonality matters!"](https://researchportal.port.ac.uk/en/publications/momentum-in-taiwan-seasonality-matters/); [MDPI JRFM 19(7):462](https://www.mdpi.com/1911-8074/19/7/462); [MPRA 37281](https://mpra.ub.uni-muenchen.de/37281/1/MPRA_paper_37281.pdf)

### Inferences
- The proposition "any obvious rule has already been arbitraged away" is roughly true for (a) US, (b) liquid, (c) price/volume-only signals, (d) after costs. It is not supported for non-US markets: Jacobs & Müller find no post-publication decay in 38 of 38 non-US markets, and positive post-publication changes in Taiwan.
- But the Taiwan numbers cut both ways. Taiwan's average unconditional anomaly return (0.29%/month EW, 0.18%/month VW, gross, long-short) is among the lower figures in the 39-country table and is before Taiwan's securities transaction tax and commissions. A long-only retail investor captures at most roughly half of a long-short spread. "Not arbitraged away" does not mean "large".
- US decay runs on a multi-year clock (most of the decay arrives in years 3–5 after publication), not instantly — relevant for judging how long a newly popularised rule might keep working in a market with more arbitrage barriers.
- The 26% US out-of-sample decline is an upper bound on data-mining bias for peer-reviewed, t > 2 academic findings. A personal backtest that searched many rules without a referee should expect a much larger haircut (see section 4).
- Signals built only from daily price/volume data are the category MP find decays most. A daily-data-only investor is fishing in the most heavily fished pond; non-price information (fundamentals, flows, ownership, events) is where decay is weaker.

### Gaps
- I did not read the full HXZ paper (paywalled); figures are from the abstract and Chen & Zimmermann's quotation of it.
- No peer-reviewed study was found that measures post-publication decay specifically for a Taiwan-only anomaly set beyond the Jacobs & Müller country row. Their sample ends around 2015, so it predates the 2020s surge in Taiwan ETF assets and quant participation.
- Chen & Zimmermann's "Publication Bias in Asset Pricing Research" ([arXiv 2209.13623](https://arxiv.org/pdf/2209.13623)) and Jensen, Kelly & Pedersen's "Is There a Replication Crisis in Finance?" surfaced in searches but were not read; their global replication results would be a useful cross-check.
- Taiwan momentum/reversal findings above are from abstracts only; magnitudes and net-of-cost results were not verified.

---

## 2. Limits to arbitrage: which characteristics make an anomaly persist, and what does that imply for capacity and a small account?

### Takeaway
Return patterns survive where they are costly or risky for large capital to trade: small/illiquid, high idiosyncratic-volatility stocks, short-sale-constrained markets, and segmented markets. This is exactly where strategy capacity is small — which is a barrier for institutions and the reason a small account can still operate there, provided its own trading costs do not eat the spread.

### Cited Findings
- [US] Post-publication returns are lower for predictors that are less costly to arbitrage — portfolios concentrated in liquid, low-idiosyncratic-risk stocks — and "returns are higher for portfolios concentrated in stocks with high idiosyncratic risk and low liquidity." Idiosyncratic risk's post-publication p-value is 0.000. — [McLean & Pontiff 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf)
- [US + INTL] Across 36 specifications with six arbitrage-cost proxies, all in-sample coefficients and 28 of 36 post-publication coefficients are significant with the predicted sign. An anomaly built on stocks with idiosyncratic risk one standard deviation above average earns 24 bps/month more in-sample in the US, 20 bps (pooled) / 12 bps (composite) more internationally, and 11 / 17 / 8 bps more post-publication. — [Jacobs & Müller 2020](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [INTL] Short-selling matters: controlling for time effects, the post-publication change is about 15 bps/month more negative in countries where short selling is feasible. — [Jacobs & Müller 2020](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)
- [US] Microcaps are the main reason anomalies "work" in equal-weighted tests: 65% of 452 fail once NYSE breakpoints and value weights are used; microcaps are about 3% of market cap. — [Hou, Xue & Zhang](https://www.nber.org/papers/w23394)
- [US] Trading costs and capacity: most anomalies with less than 50% monthly turnover still produce significant net spreads when designed to limit costs; few with higher turnover do. A buy/hold spread (stricter rule to enter than to stay) is the single most effective simple cost-mitigation technique. Capacity falls as turnover rises; size, value and profitability have the greatest capacity. — [Novy-Marx & Velikov 2016, RFS 29(1) / NBER w20721](https://www.nber.org/papers/w20721)
- [US] Net of effective bid-ask spreads and post-publication decay, the average anomaly nets ~4 bps/month. — [Chen & Velikov 2023](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/zeroing-in-on-the-expected-returns-of-anomalies/945133D5A3ECEEAF466AEE91551FD225)
- [US] Scale is a real handicap for professionals: Pástor, Stambaugh & Taylor (3,126 US funds, 1979–2011) find strong evidence of decreasing returns to scale at the industry level; fund-level estimates are negative but statistically insignificant once biases are removed. Skill rose over time but was offset by industry growth. — [Pástor, Stambaugh & Taylor 2015, JFE / NBER w19891](https://www.nber.org/papers/w19891)
- [TW] Market structure, Jan–Jul 2026: domestic individuals were about 52% of TWSE turnover (86.1% in 2000); individuals were more than 98% of margin trading; about 14.6 million trading accounts, about 170,000 (1.2%) with margin loans outstanding. — [TWSE Market Insights, 2026-09-24](https://www.twse.com.tw/market_insights/en/detail/8a8216d6a0bdcc0001a0d2d9db47007c)

### Inferences
- The stocks where mispricing survives (small, illiquid, volatile, hard to short) are the stocks where a NT$10–100 billion fund cannot build a position. A small account's "capacity advantage" is real but narrow: it is access to a part of the market that is uneconomic for large capital, not better information.
- The same characteristics raise the small investor's own costs (wide spreads, price-limit lockups, gap risk). The Novy-Marx/Velikov evidence implies low-turnover designs (monthly or slower, with hysteresis in the exit rule) are the ones with a chance of surviving costs; daily-rebalanced rules mostly are not.
- High idiosyncratic volatility is what keeps arbitrageurs away because they are leveraged, benchmarked and can be fired. An unleveraged individual who sizes positions small can tolerate that volatility — but only if truly unleveraged; margin converts the individual into the forced seller (section 3).
- Taiwan's individual share of turnover has fallen from 86% (2000) to about 52% (2026). The "retail-dominated" premise is weakening; the counterparties in large caps are increasingly institutions and ETFs.

### Gaps
- Classic theory references (Shleifer & Vishny 1997 "The Limits of Arbitrage"; Pontiff 2006 on idiosyncratic risk as the main holding cost; Stambaugh, Yu & Yuan 2015 on arbitrage asymmetry and short-leg dominance) were not fetched; they are cited inside MP and JM but I have no direct URLs or verified quotes.
- Chen, Hong, Huang & Kubik (2004, AER), "Does Fund Size Erode Mutual Fund Performance?" — the standard cite for fund-level diseconomies concentrated in small-cap funds — was searched for but not retrieved.
- No Taiwan-specific estimate of strategy capacity (NT$ that a small/mid-cap rule can absorb) or of effective spreads by size bucket was found.
- Whether the average anomaly's *short* leg (unavailable to most Taiwan retail investors) carries most of the return in Taiwan was not checked.

---

## 3. Documented structural advantages of small non-institutional investors; returns to providing liquidity to forced or price-insensitive flows

### Takeaway
The best-documented durable edge available to a patient small investor is not a predictive signal but a role: being the counterparty to forced, price-insensitive selling and getting paid as prices revert over weeks to quarters. This is documented in the US (mutual-fund fire sales), in Taiwan (individual margin-account trading) and in China (margin calls). The same Taiwan data show that individuals in aggregate lose precisely because they demand rather than supply liquidity.

### Cited Findings

**Returns to trading against forced flows**
- [US] Coval & Stafford (JFE 2007; data 1980–2003): funds with large outflows cut existing positions, creating price pressure in stocks held in common by distressed funds; "investors who trade against constrained mutual funds earn highly significant returns for providing liquidity when few others are willing or able." — [NBER w11357](https://www.nber.org/papers/w11357.pdf); published version [JFE 86(2):479–512](https://ideas.repec.org/a/eee/jfinec/v86y2007i2p479-512.html)
- [US] Magnitudes (working-paper version): for widespread fire sales, cumulative average abnormal returns of −18.13% (t = −7.58) with a reversal of +15.01% (t = 3.84) over the next 3 quarters under one threshold, and −13.02% (t = −6.36) with a full reversal of +14.57% (t = 4.93) over the next 3 quarters under another. When distressed selling is isolated (not widespread) the drop is only −2.52% in the event quarter. — [NBER w11357](https://www.nber.org/papers/w11357.pdf)
- [US] Strategy returns (working-paper version): the liquidity-provision leg alone is noisy — monthly alphas from 8 bps (t = 0.14) to just under 1.0% (t = 2.12), CAPM beta about 1.7, described as "an extremely volatile stand-alone investment". A long-short strategy exploiting the price-pressure reversal earns 1.11%–1.76% per month (t = 3.00–4.82). A front-running strategy (short likely fire-sale stocks, buy ahead of forced purchases) earns "average annual abnormal returns well over 15%". Price effects take around two quarters to build and several more to reverse. — [NBER w11357](https://www.nber.org/papers/w11357.pdf)
- [TW] Andrade, Chang & Seasholes, "Individual Investors, Trading, and Liquidity" (Taiwan margin-account trades; individuals generate 99.3% of these trades, about 40% of market volume in their sample): stocks sold fall then rise, stocks bought rise then fall; 2.42% contemporaneous price impact followed by about a 10-week reversion; liquidity providers are compensated through that mean reversion. — [HKUST summary page](https://bm.hkust.edu.hk/bizinsight/2010/04/individual-investors-trading-and-liquidity) (summary page only; journal version not read)
- [China] A study of the 2015 crash finds investors close to margin calls generate heavy selling pressure and abnormal price declines that reverse over the next 40 trading days. — [PBCSF Tsinghua working paper](https://www.pbcsf.tsinghua.edu.cn/__local/9/A2/92/7DB534DB6DD2ACB1C723A7D1836_D6A53298_1447B5.pdf) (snippet-level)

**Taiwan forced-selling mechanics and the live November 2026 episode [TW]**
- Margin-call threshold cited by TWSE is a 130% maintenance ratio. Jan–Jul 2026: market-wide maintenance ratio averaged 190.04% (low 160.33% on 2026-07-30, high 211.45% on 2026-05-26); average daily margin calls NT$97 million; average daily forced liquidations NT$33 million; an average of 728 accounts per day received margin calls in July 2026. Margin loan balance hit a record NT$631.3 billion on 2026-07-06 (previous peak NT$593.6 billion in April 2000), but only 0.41% of market cap versus 4.69% in April 2000. Margin balances are 75% electronics-related (36% semiconductors, 19% electronic components). TWSE's conclusion: "no evidence of excessive leverage". — [TWSE Market Insights, 2026-09-24](https://www.twse.com.tw/market_insights/en/detail/8a8216d6a0bdcc0001a0d2d9db47007c)
- Two months later Barclays attributed the mid-November 2026 sell-off mainly to forced liquidation of retail long positions: aggregate margin financing was "deceivingly contained" at 3.8% of market cap [note: differs from TWSE's 0.4% — different denominators/definitions, not reconciled], with risk concentrated in AI-linked single stocks; on Monday 2026-11-16 (TAIEX −6%), stocks that fell more than 7% had margin-financing ratios 4.6 times those of stocks that outperformed. Barclays judged risk-reward poor for betting against the sell-off yet. — [The Star / Bloomberg, 2026-11-18](https://www.thestar.com.my/business/business-news/2026/11/18/barclays-forced-retail-selling-behind-taiwan-rout) (media report of a sell-side note)
- What followed (computed from TWSE data): the TAIEX total-return index fell from 100,994.32 (2026-11-13) to 83,329.36 (2026-11-20), −17.5% in five sessions, then rose to 85,129.92 (11-23) and 92,785.74 (11-24), +11.3% in two sessions. — [TWSE 發行量加權股價報酬指數, Nov 2026](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20261101&response=json)

**Why individuals in aggregate lose: they demand liquidity [TW]**
- Barber, Lee, Liu & Odean (RFS 2009; complete TSE trade data 1995–1999): the aggregate portfolio of individuals suffers an annual performance penalty of 3.8 percentage points, equal to 2.2% of Taiwan's GDP; "virtually all individual trading losses can be traced to their aggressive orders." Institutions gain 1.5 percentage points a year and "both the aggressive and passive trades of institutions are profitable"; foreign institutions take nearly half of institutional profits. Loss breakdown: trading losses 27%, commissions 32%, transaction taxes 34%, market-timing losses 7%. TSE turnover averaged almost 300% a year in the sample. — [Barber, Lee, Liu & Odean, RFS 2009](https://faculty.haas.berkeley.edu/odean/papers%20current%20versions/justhowmuchdoindividualinvestorslose_rfs_2009.pdf)
- Barber, Lee, Liu & Odean, "The Cross-Section of Speculator Skill: Evidence from Day Trading" (Taiwan 1992–2006): about 360,000 individuals day trade in an average year; about 13% earn profits net of fees in a typical year; "less than 1% of day traders (1,000 out of 360,000) are able to outperform consistently." The 500 top-ranked traders earn 49.5 bps/day before fees and 28.1 bps/day after fees in the following year; bottom-ranked earn −17.5 / −34.2 bps/day. Day trading was 17% of TSE volume and individuals were 95% of it. The top 500 "are somewhat less aggressive than other day traders", and the authors identify liquidity provision as "a natural place to look for profitable day trading". — [Barber, Lee, Liu & Odean 2011 working paper](https://faculty.haas.berkeley.edu/odean/papers/day%20traders/Day%20Trading%20Skill%20110523.pdf)

**Price-insensitive index/ETF flows in Taiwan [TW]** (media, descriptive)
- Taiwan's large high-dividend ETFs reconstitute on published schedules (0056 in June and December, effective after the third Friday; 00878 in May and November), and media document large moves around inclusions — e.g. Wistron rising from NT$48.61 to NT$161.5 around its 2023 inclusion in 00878 (which coincided with the AI-server rally, so not attributable to the ETF alone) — and an asymmetry in which deletions react more sharply than additions. — [CommonWealth 天下](https://www.cw.com.tw/article/5130307); [cnyes 鉅亨](https://news.cnyes.com/news/id/5403164) (snippet-level; journalism, not event studies)

### Inferences
- The literature supports a specific, mechanism-based edge: hold cash, stay unleveraged, and buy what leveraged holders are being forced to sell, in stocks where margin balances are concentrated, then wait weeks to quarters. The horizon of documented reversals (10 weeks in Taiwan margin data, 40 trading days in China, 2–3 quarters for US fund fire sales) is one that a benchmark-hugging, redemption-exposed fund finds hard to hold and that an individual can.
- It is not a free lunch: Coval & Stafford's liquidity-provision leg has a beta of about 1.7 and unreliable stand-alone significance — it is a volatile, crash-exposed trade whose payoff is compensation for bearing that risk at the worst time. Barclays' own November 2026 stance (do not fade the sell-off yet) shows that timing entry during a liquidation cascade is hard even for professionals.
- The Barber et al. result reframes "retail edge": individuals as a group lose 3.8 points a year, two-thirds of it in commissions and transaction tax, and the remaining trading losses come from aggressive (market-taking) orders. An individual who trades rarely and uses patient limit orders removes most of the documented sources of loss before any "alpha" is needed.
- TWSE data show margin liquidations skew to older, larger accounts (ages 50–69: 38.55% of margin participants but 53.14% of liquidation amounts), consistent with forced selling being concentrated and lumpy rather than broad.
- The base rate for succeeding at high-frequency discretionary/day trading in Taiwan is about 1 in 360 for persistent success; 13% profitable in a given year is mostly luck given the lack of persistence outside the top ~1,000.

### Gaps
- I found no Taiwan event study that isolates margin-call (斷頭) liquidations and measures the subsequent abnormal return to buyers; the Andrade–Chang–Seasholes result covers margin-account trading in general, with sample years not stated on the page I read.
- No peer-reviewed event study of Taiwan ETF reconstitution (0050 / 0056 / 00878 / 00919) announcement-to-effective-date abnormal returns was found; evidence is journalistic. Whether front-running is still profitable after it became widely discussed is unknown.
- No source was retrieved for the standard arguments on career risk / benchmark constraints (e.g. Shleifer & Vishny 1997; Chevalier & Ellison 1999), window dressing, or the ability to hold cash as individual-investor advantages; these remain asserted, not evidenced, in these notes.
- Outcome of the November 2026 liquidation episode beyond 2026-11-24 is unknown; two days of rebound do not establish a reversal.
- The Barber et al. samples are 1992–2006 and 1995–1999; Taiwan halved its day-trading transaction tax in 2017 (from memory, not verified here) and market structure has changed. No update of the 3.8-point penalty on post-2015 data was found.

---

## 4. Backtest overfitting: how many rules can be tried, how to hold out data, and what haircut to apply to a backtested Sharpe ratio

### Takeaway
There is no single correct haircut: the adjustment is nonlinear in the Sharpe ratio and grows with the number of trials. Backtested annual Sharpe ratios below about 0.4 should be treated as zero; around 0.5–1.0 expect to lose a quarter to a half; only above 1.0 is the haircut modest (≤25%) — and that assumes an honest count of everything tried. With 5 years of daily data, about 45 independent configurations are enough to manufacture a Sharpe of 1 from noise.

### Cited Findings
- Minimum backtest length: "if only 5 years of data are available, no more than 45 independent model configurations should be tried, or we are almost guaranteed to produce strategies with an annualized Sharpe ratio IS of 1, but an expected Sharpe ratio OOS of zero." Upper bound: MinBTL (years) < 2·ln(N) / E[max_N]², where N is the number of independent trials and E[max_N] the in-sample Sharpe to be guarded against. MinBTL is "a necessary, non-sufficient condition to avoid overfitting." — [Bailey, Borwein, López de Prado & Zhu, "Pseudo-Mathematics and Financial Charlatanism", Notices of the AMS 61(5), 2014](https://carmamaths.org/jon/backtest.pdf)
- Hold-out is not a cure by itself: "Because the hold-out method does not take into account the number of trials attempted before selecting a model, it cannot assess the representativeness of a backtest." — [Bailey et al. 2014](https://carmamaths.org/jon/backtest.pdf)
- Overfit strategies are not merely useless: out-of-sample performance "will be around zero if the process has no memory, but it may be significantly negative if the process has memory" (overfitting to a series with mean reversion produces losses, not just noise). — [Bailey et al. 2014](https://carmamaths.org/jon/backtest.pdf)
- Probability of Backtest Overfitting (PBO): estimated by combinatorially symmetric cross-validation (CSCV) — split the performance matrix of all tried configurations into many train/test combinations and measure how often the in-sample best ranks below median out-of-sample. Published in Journal of Computational Finance (2017). — [Bailey, Borwein, López de Prado & Zhu, SSRN 2326253](https://papers.ssrn.com/abstract=2326253)
- Deflated Sharpe Ratio: corrects a reported Sharpe for selection bias under multiple testing and for non-normal returns (Journal of Portfolio Management, 2014). — [Bailey & López de Prado, SSRN 2460551](https://papers.ssrn.com/abstract=2460551)
- Haircuts (Harvey & Liu, "Backtesting", JPM 2015): "The 50% haircut is only a rule of thumb"; "it is a serious mistake to use the usual 50% haircut ... the multiple testing haircut is nonlinear. The highest Sharpe ratios are only moderately penalized, while the marginal Sharpe ratios are heavily penalized." — [Harvey & Liu 2015](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF)
- Specific numbers from the same paper: across adjustment methods and numbers of tests, "the haircut is almost always more than and sometimes much larger than 50% when the annualized Sharpe ratio is less than 0.4. On the other hand, when the Sharpe ratio is greater than 1.0, the haircut is at most 25%." With 50 trials the haircut is almost 50% for a strategy with Sharpe 0.43 but only 7.9% for one with Sharpe 0.78. In a worked example a reported annualized Sharpe of 0.912 becomes 0.438 under the BHY adjustment — a 52.0% haircut. The 50% discount is described as the de facto industry standard. — [Harvey & Liu 2015](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF)
- Significance hurdle for a new factor after accounting for data mining: t-ratio > 3.0, not 2.0. — [Harvey, Liu & Zhu, NBER w20592](https://www.nber.org/papers/w20592)
- Empirical benchmark for decay of vetted findings: peer-reviewed US anomalies lose 26% out-of-sample (upper bound on data-mining bias) and 58% post-publication. — [McLean & Pontiff 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf)

### Inferences
- Applying the MinBTL upper bound (my arithmetic on the published formula, target in-sample Sharpe of 1): 10 independent trials need more than ~4.6 years of data; 45 trials ~7.6 years by the bound (the paper's exact figure is 5 years); 100 trials ~9.2 years; 1,000 trials ~13.8 years. For a target Sharpe of 0.5 the required length is four times longer (37 years for 100 trials). With ~23 years of Taiwan daily data (2003–2026), a few hundred independent variations is the outer limit before a Sharpe of ~0.7 becomes indistinguishable from noise.
- "Independent" matters: a grid over two or three parameters is hundreds of correlated trials, fewer effective independent ones — but every indicator, universe filter, stop rule and date range a researcher tries and discards also counts, including those tried informally.
- Practical protocol consistent with these papers: (1) fix the hypothesis and a small parameter set before looking at data; (2) log every variant tried; (3) reserve a final hold-out period that is touched once; (4) report the deflated or haircut Sharpe using the logged trial count; (5) prefer rules with an economic mechanism (e.g. forced flows) over rules found by search; (6) treat backtested Sharpe < 0.4 as zero.
- Combined expectation for a self-found rule: start from the backtested excess return, cut it by a multiple-testing haircut (25–50%+ depending on Sharpe and trial count), then by a further post-discovery decay (US evidence: roughly another third), then subtract Taiwan transaction tax and commissions. A backtested 6%/year edge can plausibly be 1–2%/year live.

### Gaps
- I did not retrieve the full text of the PBO or Deflated Sharpe Ratio papers; descriptions are from abstracts. No worked DSR example with numbers is quoted here.
- None of these papers gives a Taiwan-specific calibration (e.g. effect of ±10% daily price limits and fat tails on Sharpe-ratio inference).
- No source was found quantifying realised live-versus-backtest Sharpe shrinkage for retail strategy platforms in Taiwan.

---

## 5. Taiwan base rates: TAIEX total-return index and 0050, drawdowns, TSMC concentration, active funds and active ETFs

### Takeaway
The benchmark has been exceptionally hard to beat: the TAIEX total-return index compounded at about 12.4% a year from end-2002 to end-2025 (about 13.6% to 2026-11-24), and 0050 has beaten the broad index in recent years because TSMC is now about 41% of the TAIEX and about 60% of 0050. The price of that return was drawdowns of 56% (2008) and roughly 27–34% three more times since 2020, including one in progress in October–November 2026. Over 15–20 years only about a fifth to a third of active Taiwan equity funds beat 0050 (non-peer-reviewed evidence), and the 2025 active ETFs are mostly behind 0050 since launch.

### Cited Findings

**TAIEX total-return index (發行量加權股價報酬指數) — annual returns [TW]**
All computed from TWSE daily index values, last trading day of each year; source: [TWSE MFI94U historical data](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20251201&response=json) (one file per month; I downloaded every December 2003–2025 plus selected other months).

| Year | Year-end value | Return | Year | Year-end value | Return |
|---|---|---|---|---|---|
| 2003 | 6,021.57 | +35.24%* | 2015 | 13,198.59 | −6.87% |
| 2004 | 6,478.80 | +7.59% | 2016 | 15,256.22 | +15.59% |
| 2005 | 7,187.69 | +10.94% | 2017 | 18,234.75 | +19.52% |
| 2006 | 8,944.43 | +24.44% | 2018 | 17,354.55 | −4.83% |
| 2007 | 10,062.16 | +12.50% | 2019 | 22,373.36 | +28.92% |
| 2008 | 5,728.51 | −43.07% | 2020 | 28,441.36 | +27.12% |
| 2009 | 10,502.93 | +83.34% | 2021 | 36,138.47 | +27.06% |
| 2010 | 11,928.56 | +13.57% | 2022 | 29,388.80 | −18.68% |
| 2011 | 9,783.94 | −17.98% | 2023 | 38,641.20 | +31.48% |
| 2012 | 11,050.13 | +12.94% | 2024 | 50,903.23 | +31.73% |
| 2013 | 12,723.25 | +15.14% | 2025 | 65,905.98 | +29.47% |
| 2014 | 14,172.40 | +11.39% | 2026 YTD (to 11-24) | 92,785.74 | +40.79% |

\*2003 is measured from an assumed base of 4,452.45 (the TAIEX price-index close of 2002-12-31, which I take to be the total-return index base; the series' first published value is 4,524.92 on 2003-01-02). This base is my assumption, not confirmed from a TWSE methodology page.

- Cumulative (computed, same source): end-2002 → end-2025 +1,380% (CAGR 12.43%); end-2002 → 2026-11-24 +1,984% (CAGR 13.55%); end-2005 → end-2025 CAGR 11.72%; end-2010 → end-2025 CAGR 12.07%; end-2015 → end-2025 CAGR 17.45%; end-2020 → end-2025 CAGR 18.30%. — [TWSE MFI94U](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20251201&response=json)
- Down years 2003–2025: five of 23 (2008, 2011, 2015, 2018, 2022). — computed from [TWSE MFI94U](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20251201&response=json)

**TAIEX total-return index — drawdowns (peak-to-trough on daily closes) [TW]**
Computed from [TWSE MFI94U](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20261101&response=json). Caveat: I downloaded only the months containing the known peaks and troughs, so each figure is the peak and trough *within the downloaded months listed*, not a scan of every day 2003–2026.

| Episode | Peak (date, value) | Trough (date, value) | Drawdown | Months scanned |
|---|---|---|---|---|
| 2007–08 | 2007-10-29, 11,603.63 | 2008-11-20, 5,103.05 | −56.02% | 2007-10/11/12, 2008-11/12 |
| 2015 | 2015-04-27, 15,186.32 | 2015-08-24, 11,666.06 | −23.18% | 2015-04, 2015-08 |
| 2020 | 2020-01-14, 22,714.03 | 2020-03-19, 16,228.60 | −28.55% | 2020-01, 2020-03 |
| 2022 | 2022-01-17, 36,749.36 | 2022-10-25, 26,286.65 | −28.47% | 2021-12, 2022-01, 2022-10 |
| Aug 2024 | 2024-07-11, 53,330.65 | 2024-08-05, 43,565.81 | −18.31% | 2024-07, 2024-08 |
| Apr 2025 (tariff shock) | 2024-07-11, 53,330.65 | 2025-04-09, 38,547.90 | −27.72% | 2024-07/08/12, 2025-01/02/04 |
| Apr 2025, from 2025 high | 2025-02-21, 52,472.84 | 2025-04-09, 38,547.90 | −26.54% | 2025-01/02/04 |
| Mar 2026 | 2026-02-26, 80,623.98 | 2026-03-31, 72,360.16 | −10.25% | 2026-02, 2026-03 |
| Jun–Jul 2026 | 2026-06-22, 109,231.58 | 2026-07-30, 92,058.06 | −15.72% | 2026-06/07/08 |
| Oct–Nov 2026 | 2026-10-06, 115,208.19 | 2026-11-20, 83,329.36 | −27.67% | 2026-09/10/11 |

- As of 2026-11-24 the index (92,785.74) is 19.5% below its 2026-10-06 high. — computed from [TWSE MFI94U](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20261101&response=json)
- Single-day extremes: 2025-04-07, TAIEX −2,065.87 points (−9.70%) after the US reciprocal-tariff announcement; 2026-07-17, −2,953.71 points (−6.47%), the largest one-day point drop on record at that time. — [TVBS, 2026-07](https://news.tvbs.com.tw/money/3260284) (media; snippet-level)

**Yuanta Taiwan 50 ETF (0050) — returns [TW]**
- Fund facts: inception 2003-06-25, listed 2003-06-30; total expense 0.22% (of which 0.07% non-management); AUM NT$2,286 billion (2026-11-23). — [MoneyDJ 0050 basic data](https://www.moneydj.com/etf/x/basic/basic0004.xdjhtm?etfid=0050.TW)
- Cumulative, market price, dividends included, as of 2026-11-23: 1 month −18.62%; 3 months −16.87%; 6 months −10.04%; 1 year +48.31%; 3 years +183.97%; 5 years +184.59%; 10 years +561.68%; since inception +1,865.48% (NAV basis +1,844.53%); 2026 YTD +35.31% (NAV +34.08%); 1-year annualised standard deviation 36.30%. — [MoneyDJ 0050 performance page](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=0050.TW)
- Implied CAGR (my arithmetic on the MoneyDJ figures): since inception (23.4 years) about 13.6% a year; trailing 10 years about 20.8% a year.
- On 2026-11-24, 0050 closed limit-up at NT$95.70 (+10.0%), taking 2026 YTD to +48.84% on Yahoo's dividend-adjusted series. — [Yahoo Finance 0050.TW](https://finance.yahoo.com/quote/0050.TW/history) (computed)
- Calendar-year total returns, 0050 market price versus the FTSE TWSE Taiwan 50 *price* index: 2021 +21.92% vs +19.35%; 2022 −21.37% vs −24.88%; 2023 +27.52% vs +24.87%; 2024 +48.64% vs +45.40%; 2025 +36.86% vs +33.92%. — [MoneyDJ 0050 performance page](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=0050.TW)
- Calendar-year total returns computed from Yahoo dividend-adjusted closes (reliable from 2015; Yahoo's dividend record for 0050 starts October 2013 and its pre-2014 prices are not split-adjusted, so I discard earlier years): 2015 −6.28%; 2016 +19.65%; 2017 +18.14%; 2018 −4.94%; 2019 +33.52%; 2020 +31.14%; 2021 +21.92%; 2022 −21.22%; 2023 +27.52%; 2024 +48.64%; 2025 +36.86%. 2021 and 2023–2025 match MoneyDJ exactly; 2022 differs by 0.15 points. — [Yahoo Finance 0050.TW](https://finance.yahoo.com/quote/0050.TW/history) (computed)
- 0050 versus TAIEX total return, same years (from the two series above): 0050 led by +16.9 points in 2024 and +7.4 points in 2025, and trailed by 5.1 points in 2021 and 2.5 points in 2022.
- A practitioner column puts 0050's annualised return from 2004 to early 2026 at about 12.81%. — [udn, 2026](https://udn.com/news/story/123006/9355499) (media; snippet-level)

**0050 — drawdowns [TW]**
Computed from Yahoo dividend-adjusted daily closes, full daily scan within each window. — [Yahoo Finance 0050.TW](https://finance.yahoo.com/quote/0050.TW/history)

| Episode | Peak → trough | Drawdown |
|---|---|---|
| 2015 | 2015-04-27 → 2015-08-24 | −20.96% |
| 2018 | 2018-08-30 → 2019-01-04 | −17.53% |
| 2020 | 2020-01-14 → 2020-03-19 | −28.22% |
| 2022 | 2022-01-17 → 2022-10-25 | −33.83% |
| Aug 2024 | 2024-07-11 → 2024-08-05 | −21.30% |
| Apr 2025 | 2025-01-07 → 2025-04-09 | −27.48% |
| Jun–Jul 2026 | 2026-06-22 → 2026-07-30 | −15.37% |
| Oct–Nov 2026 | 2026-10-06 → 2026-11-20 | −27.51% |

**TSMC concentration [TW]**
- TSMC's weight in the TAIEX: 41.992% on 2026-05-29 (index 44,732.94) and 41.478% on 2026-08-31 (index 46,128.47; TSMC NT$2,405). Next largest on 2026-08-31: MediaTek 4.19%, Delta Electronics 3.18%, Hon Hai 2.33%, ASE 1.74%; each NT$1 move in TSMC ≈ 7.96 index points. — [StockFeel 股感, updated 2026-09-18](https://www.stockfeel.com.tw/?p=172822) (financial-education site computing from TWSE data)
- "TSMC accounts for over 40% of the benchmark's weighting"; Taiwan's market was still up about 40% for 2026 as of 2026-11-18. — [The Star / Bloomberg, 2026-11-18](https://www.thestar.com.my/business/business-news/2026/11/18/barclays-forced-retail-selling-behind-taiwan-rout)
- TSMC's weight in 0050: about 15% two decades ago; approaching 60% in January 2025; as high as 61.3% as of 2025-10-03. 0050's index rules date from 2003 and carry no 30% single-stock cap. — [Pocket 口袋學堂](https://www.pocket.tw/school/articles/5088/); [經濟日報 money.udn.com](https://money.udn.com/money/story/5607/9054944) (media; snippet-level, and I could not confirm which udn article carried the 61.3% figure)
- 0050 added more than 180,000 lots of TSMC in 2025, becoming its fifth-largest shareholder; TSMC rose 44% in 2025 and 40.9% in 2026 through 2026-04-24. — [經濟日報, 2026-04-25](https://money.udn.com/money/story/5607/9463183)

**Active Taiwan equity mutual funds versus the index [TW]**
- Non-peer-reviewed analysis by a finance writer (清流君) using the TEJ database: about 370 Taiwan-equity active fund strategies, share classes merged, liquidated/merged funds kept in the denominator. Share beating 0050 as of 2026-07-02: 3 years 51.1%; 5 years 53.9%; 10 years 54.9%; 15 years 35.3%; 20 years 19.8%. — [中時 wantrich, 2026-07-06](https://wantrich.chinatimes.com/news/20260706900386-420101) (snippet-level; page returned HTTP 403 when fetched)
- The result is highly sensitive to the end date: a separate April 2026 article using a different count puts the 10-year win rate at about 43% as of March 2026 (35 funds ahead; the rest behind 0050 or merged/liquidated) and only about 20% using March 2025 as the end date. — [今周刊 Business Today, 2026-04](https://www.businesstoday.com.tw/article/category/183013/post/202604210020/) (media; snippet-level)
- Short-window counter-example: in the year to April 2026, 36 general Taiwan equity funds returned over 200% including dividends versus 84.9% for the weighted index. — [經濟日報, 2026-04-17](https://udn.com/news/story/10103/9448041) (media; no beat-rate, no dead-fund adjustment)

**Active ETFs launched since 2025 versus 0050 [TW]**
All ETF figures from MoneyDJ performance and basic-data pages, market-price basis with dividends, as of 2026-11-24: [00981A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00981A.TW), [00980A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00980A.TW), [00982A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00982A.TW), [00985A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00985A.TW), [00984A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00984A.TW). 0050 comparison figures over matching windows are computed from [Yahoo dividend-adjusted closes](https://finance.yahoo.com/quote/0050.TW/history).

| ETF | Inception | Total expense | Since inception | 0050 same window (computed) | 2026 YTD | 1 month | 1-yr ann. SD / beta |
|---|---|---|---|---|---|---|---|
| 00981A 主動統一台股增長 | 2025-05-15 | 1.67% | +137.28% | ≈ +115% | +38.77% | −21.82% | 50.22% / 1.27 |
| 00980A 主動野村臺灣優選 | 2025-04-22 | 1.07% | +104.73% | ≈ +152% | +29.58% | −22.00% | 44.20% / 1.18 |
| 00982A 主動群益台灣強棒 | 2025-05-13 | 1.34% | +89.09% | ≈ +115% | +25.27% | −21.18% | 46.24% / 1.24 |
| 00985A 主動野村台灣50 | 2025-07-08 | 0.88% | +84.73% | not computed | +38.44% | −16.76% | 38.19% / 0.98 |
| 00984A 主動安聯台灣高息 | n/a | n/a | +36.60% | not computed | +20.36% | −18.99% | 37.63% / 1.08 |
| 0050 (reference) | 2003-06-25 | 0.22% | — | — | +48.84% (Yahoo, 11-24) | −18.62% (MoneyDJ, 11-23) | 36.30% / 0.98 |

- TAIEX total-return index 2026 YTD to 2026-11-24: +40.79% (computed, TWSE) — all five active ETFs above are behind both 0050 and the TAIEX total-return index for 2026 to date.
- 00981A is the largest active ETF at NT$224.4 billion AUM (2026-11-23) and is the only one of the three earliest launches ahead of 0050 since inception. — [MoneyDJ 00981A basic data](https://www.moneydj.com/etf/x/basic/basic0004.xdjhtm?etfid=00981A.TW)
- The lead is path-dependent: mid-2026 media reported 00981A at +94.63% from end-2025 to 2026-06-23 versus +70.20% for 0050, with a deeper interim drawdown (−20.17% vs −11.41%). By 2026-11-24 the YTD ranking had reversed (00981A +38.77% vs 0050 +48.84%); 00981A's monthly returns versus the TAIEX total-return index were +22.45 points in April 2026 and −10.56 points in July and −7.02 points in October. — [中時 wantrich, 2026-07-03](https://wantrich.chinatimes.com/news/20260703900252-420401) (snippet-level); [MoneyDJ 00981A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00981A.TW)
- Active ETFs launched in 2026 were down far more than 0050 in the autumn 2026 sell-off: six-month returns of −32% to −37% for 00987A, 00991A and 00992A (as of 11-23/11-24) versus −10.04% for 0050 (11-23). — [MoneyDJ 00987A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00987A.TW); [00991A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00991A.TW); [00992A](https://www.moneydj.com/etf/ea/et012001.djhtm?etfid=00992A.TW)

### Inferences
- Honest expectation-setting: the hurdle is not "make money" but "beat roughly 12–13% a year compounded over 23 years, with dividends, at 0.22% cost". Over 2016–2025 the hurdle was about 17–20% a year. Very few systematic or discretionary approaches clear that net of Taiwan's transaction tax.
- 0050 and the TAIEX are now a concentrated bet: about 41% (TAIEX) and about 60% (0050) in one company. Benchmark-relative results for any diversified strategy are dominated by whether TSMC out- or under-performs. A diversified small/mid-cap rule can be "right" and still trail for years while TSMC leads, and vice versa — the 2021–2022 versus 2024–2025 pattern in 0050 − TAIEX shows both regimes.
- The same concentration is the plausible reason long-horizon active-fund win rates against 0050 are so low, and the reason win rates swing from ~20% to ~55% depending on the end date; the 3–10 year "about half beat 0050" figures as of mid-2026 follow a period of extreme mid-cap AI-supply-chain strength and should not be read as skill.
- Drawdown base rate: an investor in the index should expect a 25–35% drawdown roughly every two to three years on recent experience (2020, 2022, 2025, 2026) and one of 50%+ in a multi-decade horizon (2008). Any strategy claiming to "beat the market" has to be judged on whether it changes this, not just on CAGR.
- Active ETFs since 2025 show higher beta (1.18–1.29) and volatility (44–50% versus 36%) than 0050 with 4–8 times the expense ratio; their out-performance windows look like leveraged exposure to the same AI-supply-chain factor rather than a distinct edge, and 18 months is far too short to distinguish.

### Gaps
- **0050 calendar-year returns for 2003–2014** could not be sourced to a primary table (Yuanta factsheet not retrieved; the Smart 智富 "0050過去19年報酬率整理" article was found by title only — its headline says 15 up years, 4 down years, best year 74% over 2003–2021). The TAIEX total-return table above is the verified proxy for those years.
- **0050's 2008 drawdown** is not available from the Yahoo series (starts 2009); the TAIEX total-return figure (−56.02%) is the proxy.
- TAIEX total-return drawdowns are based on selected months, not a full daily scan; a deeper trough or higher peak in a month I did not download (e.g. Sep–Nov 2024 for the pre-April-2025 peak) cannot be ruled out, though the year-end values are exact.
- **TSMC's historical weight in the TAIEX** (e.g. 2010, 2015, 2020) was not found from a primary source; only 2026 values and the 0050 trajectory (15% → 60%+) are sourced.
- **No S&P SPIVA scorecard for Taiwan** and no SITCA (投信投顧公會) official beat-rate statistic was found. The only long-horizon evidence is one writer's TEJ-based tabulation (survivorship-adjusted by his description, but unaudited) benchmarked to 0050 rather than the TAIEX total-return index.
- The regulatory single-stock concentration limit on Taiwan mutual funds and active ETFs (which would mechanically prevent matching a 41–60% TSMC weight) was not verified.
- Inception dates and expenses for 00984A were not retrieved; 0050 same-window comparisons for 00985A and 00984A were not computed.
- MoneyDJ's 0050 page was dated 11-23 while active-ETF pages were dated 11-24; the 0050 1-month figure in the table is therefore one (very volatile) day stale.

---

## 6. Credible, documented cases of systematic rule-based strategies beating the TAIEX total return net of costs over long live periods

### Takeaway
I found none. The only long, live, auditable rule-based track records in Taiwan are smart-beta/index ETFs, and every one I checked trails 0050 on total return over its live history through 2026-11-24. The documented winners in Taiwan data are a tiny group of highly active individual traders (under 1%), whose methods are not disclosed and whose results are not a rule that can be copied.

### Cited Findings
- [TW] Live total returns of rule-based Taiwan ETFs versus 0050 over identical windows ending 2026-11-24, computed from Yahoo dividend-adjusted closes (windows start 2015-01-05 or the ETF's first trading day, whichever is later). — [Yahoo Finance, e.g. 0056.TW](https://finance.yahoo.com/quote/0056.TW/history); [00713.TW](https://finance.yahoo.com/quote/00713.TW/history); [00878.TW](https://finance.yahoo.com/quote/00878.TW/history); [0051.TW](https://finance.yahoo.com/quote/0051.TW/history); [00733.TW](https://finance.yahoo.com/quote/00733.TW/history); [00850.TW](https://finance.yahoo.com/quote/00850.TW/history); [006208.TW](https://finance.yahoo.com/quote/006208.TW/history)

| ETF (rule) | Window start | ETF cumulative / annualised | 0050 cumulative / annualised |
|---|---|---|---|
| 0056 (high dividend) | 2015-01-05 | +372% / 14.0% | +721% / 19.4% |
| 0051 (mid-cap 100) | 2015-01-05 | +481% / 16.0% | +721% / 19.4% |
| 006208 (same Taiwan 50 index) | 2015-01-05 | +732% / 19.5% | +721% / 19.4% |
| 00713 (high dividend, low volatility) | 2017-09-19 | +267% / 15.2% | +513% / 21.8% |
| 00733 (small/mid-cap factor) | 2018-05-04 | +271% / 16.5% | +526% / 23.9% |
| 00850 (ESG) | 2019-08-15 | +439% / 26.0% | +494% / 27.7% |
| 00878 (ESG high dividend) | 2020-07-10 | +229% / 20.5% | +383% / 28.0% |

- [TW] For reference, the TAIEX total-return index compounded at about 17.1% a year from end-2014 (14,172.40) to 2026-11-24 (92,785.74) — so 0056 and 0051 trailed the broad total-return index as well as 0050 over that window. — computed from [TWSE MFI94U](https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date=20261101&response=json)
- [TW] A Smart 智富 comparison found 0056 beat 0050 in 5 of 14 calendar years (2008–2021), falling about 5 points more than 0050 in 2008 and rising about 22 points less in 2020. — [Smart 智富, updated 2022-01-28](https://smart.businessweekly.com.tw/Reading/IndepArticle.aspx?id=6006464) (media)
- [TW] Documented persistent winners exist but are rare and not rule-disclosed: the 500 top-ranked Taiwan day traders earned 28.1 bps per day after fees in the subsequent year (1992–2006), yet fewer than 1% of about 360,000 day traders outperform consistently. — [Barber, Lee, Liu & Odean 2011](https://faculty.haas.berkeley.edu/odean/papers/day%20traders/Day%20Trading%20Skill%20110523.pdf)
- [TW] In aggregate the winners in Taiwan are institutions (+1.5 points a year after costs, with foreign institutions taking nearly half), at individuals' expense (−3.8 points a year), 1995–1999. — [Barber, Lee, Liu & Odean 2009](https://faculty.haas.berkeley.edu/odean/papers%20current%20versions/justhowmuchdoindividualinvestorslose_rfs_2009.pdf)
- [US] Academic anomaly strategies as a class net about 4 bps a month after costs and post-publication decay. — [Chen & Velikov 2023](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/zeroing-in-on-the-expected-returns-of-anomalies/945133D5A3ECEEAF466AEE91551FD225)

### Inferences
- The absence of evidence is itself the base rate: over the last decade, simple transparent tilts (dividend yield, low volatility, mid-cap, ESG) all lost to cap-weighting in Taiwan, mostly because they under-weight TSMC. Any backtest that "beats 0050" over 2015–2026 should be checked first for whether it simply held more TSMC/AI supply chain or used leverage.
- A realistic framing for a small investor is not "find a rule that beats 0050" but "hold the index as the core, and use the structural role from section 3 (unleveraged cash deployed into forced selling) as an occasional, mechanism-based overlay" — the evidence supports the mechanism, not a persistent stock-picking rule.
- Because 0050's own lead over the broad market is a single-stock concentration effect, the TAIEX total-return index is the fairer benchmark for a diversified rule, and 0050 the fairer opportunity cost.

### Gaps
- No audited, live, multi-year net-of-cost track record of a published rule-based Taiwan equity strategy (quant fund, strategy platform, or newsletter) was found. I did not search Taiwan quant-platform communities (e.g. FinLab, XQ) or hedge-fund databases; claims there are typically backtests or self-reported.
- The Yahoo-based ETF comparison depends on Yahoo's dividend records (which begin in 2013 for older ETFs); windows were started in 2015 to avoid the incomplete period, so 0056's and 0051's 2008–2014 live history is excluded.
- 00733 and 00713 were not compared against the TAIEX total-return index over their exact windows (the needed monthly files were not downloaded).
- No data was found on Taiwan-domiciled quantitative mutual funds as a category versus the index.
