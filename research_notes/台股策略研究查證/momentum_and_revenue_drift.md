# Price momentum, short-term reversal, and monthly-revenue / earnings-announcement drift in Taiwan (TWSE + TPEx), and whether the effects have decayed

Research date: 2026-11-24. Verification labels used on every finding:

- **[FULL TEXT]** = I read the paper's own text (PDF text extracted locally).
- **[ABSTRACT]** = I read the abstract / repository record only; numbers not in the abstract are not verified.
- **[SNIPPET]** = known only from a search-engine summary of the page; treat numbers as provisional until the paper is opened.
- **[PRACTITIONER]** = non-peer-reviewed vendor/blog backtest.

Publisher pages for Wiley, ScienceDirect, SSRN and Springer refused automated access (HTTP 403 / login redirect), so several peer-reviewed papers could only be checked at abstract or snippet level. This is flagged per item.

---

## 1. Does cross-sectional price momentum work in Taiwan? (Chui-Titman-Wei 2010 and other studies; horizons, size groups, conditioning; short-term reversal)

### Takeaway
The peer-reviewed consensus is that plain Jegadeesh-Titman style momentum does NOT earn a reliable premium in Taiwan: Chui, Titman and Wei (2010) list Taiwan as one of only four of their 41 countries with non-positive momentum profit, and Taiwan-specific papers through 2023 still open by calling Taiwan a "no momentum" market. Momentum reappears only after conditioning (market-state continuation, return persistency, recency of the 52-week high, shorter horizons), and unconditioned winners/losers show reversal rather than continuation.

### Cited Findings

**Chui, Titman and Wei (2010)**
- Bibliographic: Chui, A.C.W., Titman, S., Wei, K.C.J., "Individualism and Momentum around the World," Journal of Finance 65(1), 361-392, 2010, DOI 10.1111/j.1540-6261.2009.01532.x. [ABSTRACT] — [RePEc](https://ideas.repec.org/a/bla/jfinan/v65y2010i1p361-392.html)
- Abstract-level claim: individualism (Hofstede index) is positively associated with trading volume, volatility and the magnitude of momentum profits. [ABSTRACT] — [Wiley](https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1540-6261.2009.01532.x)
- Sample described in search summaries as 41 countries, 1980-2003. [SNIPPET] — [RePEc](https://ideas.repec.org/a/bla/jfinan/v65y2010i1p361-392.html)
- Taiwan result: the paper's text states that all countries except four (Japan, Korea, Taiwan, Turkey) show positive momentum profits, and 25 of the positive ones are statistically significant. The result is in **Table III** (not Table I). [SNIPPET of Wiley full text] — [Wiley](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.2009.01532.x)
- Taiwan row as surfaced by the search engine: `0.347 (0.39) · 0.549 (0.57) · −0.202 (−0.48)`. The same snippet shows Japan as 0.883 / 0.922 / −0.039 and Korea as 1.257 / 1.594 / −0.337. Column labels were NOT visible; see Inferences. [SNIPPET] — [Wiley](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.2009.01532.x)
- Design per snippet: stocks ranked each month on past six-month cumulative return; bottom third = losers, top third = winners; returns are monthly, in US dollars. [SNIPPET] — [Wiley](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.2009.01532.x)
- Search summaries state that East Asian countries score low on individualism and that removing them does not change the paper's main result. [SNIPPET] — [HKUST BizInsight](https://bm.hkust.edu.hk/bizinsight/2010/05/roll-cross-cultural-differences-momentum-profits)

**Other cross-country evidence**
- Hameed and Kusnadi (2002), "Momentum Strategies: Evidence from Pacific Basin Stock Markets," Journal of Financial Research: summarised by later literature as finding insignificant momentum returns in Malaysia, South Korea, Taiwan and Thailand over 1981-1994, and "virtually no evidence" of momentum profits in six Pacific Basin markets. [SNIPPET, secondary] — [ResearchGate record](https://www.researchgate.net/publication/227375061_Momentum_Strategies_Evidence_from_Pacific_Basin_Stock_Markets)
- A multi-country 52-week-high study reports that in seven markets (Japan, Norway, Russia, Singapore, South Korea, Spain, Taiwan) none of three momentum strategies (price momentum, industry momentum, 52-week high) has significant profits. [SNIPPET; attribution to this specific paper is my best match and should be checked] — [ScienceDirect, "The 52-week high momentum strategy in international stock markets", J. Int. Money & Finance](https://www.sciencedirect.com/science/article/abs/pii/S0261560610001099)
- Fama and French international factors do NOT cover Taiwan: the "Asia Pacific ex Japan" region consists of Australia, Hong Kong, New Zealand and Singapore; the full developed list has no Taiwan. So Fama-French (2012) cannot be cited for a Taiwan-specific momentum number. [FULL TEXT of data-library page] — [Ken French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/f-f_3developed.html)
- Jacobs and Müller, "Anomalies across the globe": implements 241 published anomalies country by country; the Taiwan row is reported as 187 anomalies with a 1987 start and significant equal- and value-weighted composite long/short returns. [SNIPPET] — [UniCredit WP 135](https://www.unicreditgroup.eu/content/dam/unicreditgroup-eu/ucfoundation/WorkingPapers/2019/wp-135-Jacobs-e-Mueller.pdf)

**Taiwan-specific papers**
- Du, Huang and Liao (2009), "Why is there no momentum in the Taiwan stock market?", Journal of Economics and Business 61(2), 140-152: DOWN market states occur more often in Taiwan than in the US and momentum profits are more negative following DOWN markets in Taiwan; the authors attribute the absence of momentum to state-dependence (Cooper, Gutierrez, Hameed 2004) more than to culture (the Chui-Titman-Wei explanation). [ABSTRACT] — [RePEc](https://ideas.repec.org/a/eee/jebusi/v61y2009i2p140-152.html)
- Lin, Ko, Feng and Yang (2016), "Market dynamics and momentum in the Taiwan stock market," Pacific-Basin Finance Journal 38, 59-75: momentum profits are significantly positive when the market continues in the same state, and momentum strategies show significant reversals during market transitions; profits concentrate in stocks attracting more investor attention (overconfidence interpretation). No magnitudes in the abstract. [ABSTRACT] — [RePEc](https://ideas.repec.org/a/eee/pacfin/v38y2016icp59-75.html)
- Chen, Hsieh and Lee (2023), "Revisiting the momentum effect in Taiwan: The role of persistency," Pacific-Basin Finance Journal 78, article 101943: a strategy buying persistent winners and shorting persistent losers earns significant intermediate-term profits; the weak plain-momentum effect is attributed to non-persistent winners and losers, which show a strong short-term reversal of about −0.79% per month over a six-month holding period. Sample period not verified. [SNIPPET for the −0.79% figure; ABSTRACT for the rest] — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X23000094); [NCCU repository record](https://nccur.lib.nccu.edu.tw/ir/handle/140.119/149411)
- Ho, Hsiao, Lo and Yang (2023), "Momentum investing and a tale of intraday and overnight returns: Evidence from Taiwan," Pacific-Basin Finance Journal: introduction restates that Taiwan "has been widely documented to have no momentum effect"; the paper decomposes past returns into intraday and overnight components. [SNIPPET] — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X23002226)
- "Overnight returns and investor sentiment: Further evidence from the Taiwan stock market" (Pacific-Basin Finance Journal, 2023): overnight returns produce short-term persistence and long-term reversal on the TWSE, both driven by sentiment. [SNIPPET] — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X23001646)
- "Retrieving almost stochastic dominance momentum in Taiwan stock market" (Pacific-Basin Finance Journal, 2024): excess returns of the ASD-based momentum rule are most pronounced with shorter ranking and holding periods. [SNIPPET] — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X24000192)
- "Momentum in machine learning: Evidence from the Taiwan stock market" (Pacific-Basin Finance Journal, 2023): ML long-short returns drop significantly when momentum-related variables are removed, i.e. momentum-type inputs carry information when combined non-linearly. [SNIPPET] — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X23002494)
- "The 52-week high and momentum in the Taiwan stock market: Anchoring or recency biases?" (International Review of Economics & Finance): the plain 52-week-high strategy yields insignificant momentum returns in Taiwan, while a recency-based variant (how recently the high was reached) produces significant returns. Authors/year not verified (publisher page blocked). [SNIPPET] — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1059056015001859)
- A later Taiwan paper ("The Effect of the Movement in 52-Week High on Momentum Profit: The Evidence from Taiwan," corresponding author Tzu-Pu Chang) finds the 52-week-high strategy dominant in cross-sectional regressions, stronger subsequent winner returns when the price/52-week-high ratio is driven by a downward update of the high, and confirms momentum crashes in Taiwan. [SNIPPET] — [IJBESAR PDF](https://ijbesar.af.duth.gr/docs/volume16_issue1/16_01_07.pdf)
- "Momentum in Taiwan: Seasonality matters!" (Applied Economics Letters, 2010) exists and cites Chui-Titman-Wei; its specific findings were not opened. [SNIPPET] — [ResearchGate record](https://www.researchgate.net/publication/227360214_Momentum_in_Taiwan_Seasonality_matters)

### Inferences
- The Taiwan snippet row from Chui-Titman-Wei is internally consistent with columns Winner / Loser / Winner−Loser: 0.347 − 0.549 = −0.202, and the Japan and Korea rows obey the same arithmetic (0.883 − 0.922 = −0.039; 1.257 − 1.594 = −0.337). On that reading Taiwan's six-month momentum profit is **−0.202% per month, t = −0.48** (negative, statistically insignificant). This is a reconstruction from an unlabeled snippet, not a direct reading of the table.
- "Momentum does not work in Taiwan" is correctly attributed to Chui-Titman-Wei (2010) for the unconditional 6-month strategy. "Taiwan has significant reversal" is NOT what that table shows (t = −0.48); the reversal evidence comes from Taiwan-specific conditional studies (Lin et al. 2016; Chen-Hsieh-Lee 2023).
- Peer-reviewed support for momentum in Taiwan is conditional: (i) market-state continuation, (ii) persistent winners/losers, (iii) recency of the 52-week high, (iv) shorter ranking/holding windows, (v) ML combinations. A claim that "momentum works in Taiwan" needs one of these qualifiers attached.
- Practitioner backtests that show very strong short-horizon momentum in 2015-2026 (see Question 5) do not contradict the academic record directly: the samples start later, use long-only top-N portfolios in a strong bull market, and mix momentum with trend and revenue filters.

### Gaps
- Chui-Titman-Wei Table III column headers, the Taiwan sample start date, and the number of Taiwan stocks were not directly read (Wiley returned 403; a UC Riverside-hosted copy returned 404).
- Griffin, Ji and Martin (2003, Journal of Finance, "Momentum Investing and Business Cycle Risk: Evidence from Pole to Pole"): Taiwan-specific number NOT verified; search results only confirmed the paper exists and reports momentum profits outside the US generally.
- Hameed and Kusnadi (2002): Taiwan-specific magnitudes not verified, only secondary summaries.
- Rouwenhorst (1999) emerging-market momentum (which includes Taiwan) was not checked.
- No direct citation was found for the classic one-week or one-month reversal (Jegadeesh 1990 / Lehmann 1990 style) magnitudes in Taiwan. Short-term reversal evidence above is indirect (non-persistent stocks, market-state transitions, overnight returns).
- No Taiwan-specific peer-reviewed evidence on industry momentum or residual momentum was found.
- No evidence was found on momentum by size group in Taiwan.
- From memory, not verified here: Jacobs and Müller (JFE 2020) conclude that the United States is the only country with a reliable post-publication decline in anomaly returns. If used, this needs to be checked against the paper.

---

## 2. Do Taiwan's mandatory monthly revenue disclosures predict subsequent returns? Studies, signals, horizons, magnitudes

### Takeaway
Yes, at every level of evidence checked: Taiwan-journal papers by 顧廣平 (Ku) document a revenue-surprise ("sales momentum") long-short effect significant for 1-12 month holding periods, an English working paper replicates the one-month effect for 1998-2012, and recent English-journal papers (2025-2026) confirm year-over-year revenue momentum and a roughly 20-trading-day positive drift after record-high revenue. The verified event-window magnitude is modest: good-minus-bad news cumulative abnormal return of about 2.4% over days −5 to +10, of which about 0.9% accrues after day +1.

### Cited Findings

**Regulatory setting**
- Securities and Exchange Act Art. 36 requires TWSE/TPEx companies to announce and file the prior month's operating revenue by the 10th of each month. Before 2003, shipping firms could delay to month-end, financial firms to the 15th, and financials with foreign branches to month-end; this was abolished in early 2003. [FULL TEXT] — [Ku 2017, 中山管理評論](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Before the 2 June 2010 amendment, quarterly reporting deadlines were 30 April (Q1 and prior-year annual), 31 August (half-year) and 31 October (Q3), leaving a six-month gap after Q3 during which monthly revenue was the only regular fundamental release. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Announcements are usually made after the close. [SNIPPET] — [Lai et al., Finance Research Letters](https://www.sciencedirect.com/science/article/abs/pii/S154461232600440X)
- Late filing is fined NT$240,000 to NT$2.4 million (press explainer). [SNIPPET] — [理財周刊](https://www.moneyweekly.com.tw/ArticleData/Info/article/150373)
- A vendor page states insurers' deadline is extended to the 15th starting FY2026. [PRACTITIONER, not cross-checked] — [TEJ](https://www.tejwin.com/en/insight/monthly-revenue-info-part2/)

**顧廣平 (Ku, K.P.) 2010 — the foundational Taiwan revenue-momentum paper**
- 顧廣平, 2010,「營收動能策略」(Sales Momentum Strategies), 管理學報 (Journal of Management) 27(3), 267-289. Citation confirmed in two independent reference lists. [FULL TEXT of citing papers] — [Ku 2017 reference list](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf); [Fu & Chen reference list](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Signal: standardized unexpected sales (SUS) estimated from monthly revenue of TWSE and TPEx firms; long top 20% SUS ("sales winners"), short bottom 20% ("sales losers"). [ABSTRACT] — [Airiti](https://www.airitilibrary.com/Article/Detail/02559838-201006-201007050074-201007050074-267-289)
- Result: significantly positive average returns for holding periods of 1 to 12 months; robust to controls for sample period, season, exchange, industry, size, turnover, book-to-price, past return, earnings surprise and risk; related to earnings momentum. [ABSTRACT] — [Airiti](https://www.airitilibrary.com/Article/Detail/02559838-201006-201007050074-201007050074-267-289)
- Long-horizon reversal: cumulative average returns of the sales-momentum portfolio are significantly negative in holding months 25-36, read as consistent with behavioral theories. [ABSTRACT] — [Airiti](https://www.airitilibrary.com/Article/Detail/02559838-201006-201007050074-201007050074-267-289)
- SUS model (as restated in Ku 2017): seasonal random walk with drift, expected revenue = revenue 12 months earlier + drift, surprise scaled by its standard deviation. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)

**顧廣平 2011**
- 顧廣平, 2011,「盈餘與營收動能」(Earnings and Sales Momentum), 管理學報 28(6), 521-544 (as cited in Ku 2017). Findings not opened. [FULL TEXT of citing paper for the citation only] — [Ku 2017 reference list](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf); [Airiti record](https://www.airitilibrary.com/Article/Detail/02559838-201112-201201170003-201201170003-19-42)

**顧廣平 2017 — event study around actual announcement dates (fully read)**
- 顧廣平, 2017,「月營收宣告與行為偏誤」(Monthly Sales Announcements and Behavioral Bias), 中山管理評論 (Sun Yat-sen Management Review) 25(1), 63-100, DOI 10.6160/2017.03.02. [FULL TEXT] — [NSYSU PDF](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Sample: TWSE and TPEx common stocks, January 1996 to December 2011 (192 monthly announcements); 1,576 firms, 159,913 firm-month announcements; firms per month rise from 270 (Jan 1996) to 1,217 (Dec 2011), average about 833. Data from TEJ. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Event date: first media report of the revenue figure (TEJ news database covering 工商時報, 經濟日報, 電子時報, 財訊快報, 精業嘉實); an actual date was found for 60.4429% of observations; the rest are assigned the 10th. The paper notes prior Taiwan studies all used the 10th as day 0 even though it is the deadline, not the actual date. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Signal: each month stocks are split into terciles by SUS; top tercile = good news (G), bottom = bad news (B), middle = no news (N). Abnormal returns are relative to a 3×3 size/book-to-market matched reference portfolio. Window: day −5 to day +10. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Table 2 magnitudes (percent): 
  - Day 0 AR: G +0.1871 (t 12.88), B −0.1307 (t −8.41), G−B 0.3178 (t 13.78).
  - Day +1 AR (the largest): G +0.3160 (t 16.27), B −0.2617 (t −13.86), G−B 0.5778 (t 17.77).
  - Day +2 AR: G−B 0.2512 (t 10.84); day +3: 0.1547 (t 7.58); day +5: 0.0841 (t 4.04); day +10: 0.0687 (t 3.25).
  - CAR(−5,−1): G−B 0.5985 (t 9.84), i.e. a visible pre-announcement run-up.
  - CAR(−5,0): G−B 0.9164; CAR(−5,+1): 1.4941; CAR(−5,+5): 2.1223; CAR(−5,+10): **2.4131 (t 18.78)**.
  - CAR(−5,+10) by leg: G +1.2891 (t 17.36), B −1.1239 (t −12.87), N −0.1590.
  [FULL TEXT] — [Ku 2017, Table 2](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Main (behavioral) result: conditional on the current month's news, stocks with a run of prior good revenue news earn significantly LOWER announcement-window returns than stocks with a run of prior bad news, i.e. price reversal consistent with representativeness-driven overreaction to a streak; the longer the streak (2-3 vs 6 months of SUS), the stronger the bias. The paper explicitly suggests buying persistent-bad-news and selling persistent-good-news portfolios into the next announcement. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Earlier Taiwan literature cited by Ku 2017 for information content of monthly revenue: 簡雪芳 (1998, NTU PhD dissertation,「月營收公告資訊內涵之相關研究」) and 劉毅馨、蔡彥卿 (2006,「月營收宣告期間私有資訊交易之探討」, 管理與系統 13(1), 47-76). [FULL TEXT] — [Ku 2017 reference list](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- 金成隆與張耿尉 (1998) are cited in secondary sources as finding that monthly revenue announcements have information content and that unexpected monthly revenue is positively related to returns. [SNIPPET, secondary] — [財金論文叢刊 2014, CYUT](https://www.cyut.edu.tw/~finance/10/download/2014-12/2014v2-2.pdf)

**顧廣平 2022 — record-high revenue**
- 顧廣平, 2022,「營收創新高動能策略」(The Highest Monthly Sales Momentum Strategy), 證券市場發展季刊 34(2), 145-178, DOI 10.6529/RSFM.202206_34(2).0004. [ABSTRACT] — [Airiti](https://www.airitilibrary.com/Publication/alDetailedMesh?DocID=1023280X-202206-202206300008-202206300008-145-178)
- Signal: ratio of current monthly sales to the firm's highest monthly sales (nearness to record high). Result: significantly positive average returns for 1-12 month holding periods, robust to controls for price momentum, 52-week-high momentum, earnings momentum, sales (SUS) momentum, investor attention and risk; NO long-term reversal (interpreted as overreaction to good news near the high and underreaction to bad news far from it). Sample period and magnitudes are not in the abstract. [ABSTRACT] — [Airiti](https://www.airitilibrary.com/Publication/alDetailedMesh?DocID=1023280X-202206-202206300008-202206300008-145-178)

**Fu and Chen (2013 working paper)**
- Hsiao-Peng Fu (Providence University) and Sheng-Hung Chen (Nanhua University), "Investor sentiment and revenue surprises: The Taiwanese experience," EFMA 2013 annual meeting submission (working paper, not confirmed as published). [FULL TEXT] — [EFMA PDF](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Sample: TWSE-listed common stocks (including delisted), January 1998 to July 2012, TEJ data; excludes price below NT$1 or market cap below NT$50 million; sentiment tests use January 2001 to July 2012 (Taiwan Consumer Confidence Index stock-investment sub-index, orthogonalised to macro variables). [FULL TEXT] — [EFMA PDF](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Signal: SUR = (Revenue_t − Revenue_t−12 − mean of that difference over the prior 24 months) / its standard error, needing at least 18 months of data; four portfolios SUR1 (big negative) to SUR4 (big positive); value-weighted; held for months t+1 to t+12. [FULL TEXT] — [EFMA PDF](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Result: the SUR4−SUR1 hedge portfolio's one-month return is significantly positive (Table 4 Panel A), which the authors say supports Ku (2010)'s post-revenue-announcement drift. The table itself was not in the extractable text, so the unconditional magnitude is not verified. [FULL TEXT, magnitude missing] — [EFMA PDF](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Important design caveat stated by the authors: because the holding period starts in the month AFTER the announcement month, returns between the announcement (by the 10th) and month-end are excluded, so their estimate understates total drift. [FULL TEXT] — [EFMA PDF, footnote 13](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Sentiment conditioning: the revenue anomaly is stronger after high sentiment, mainly when two consecutive revenue surprises are used and mainly from the bad-news leg; the sentiment-driven return difference lasts about 6 months. One reported figure: an optimistic-minus-pessimistic difference in SUR4−SUR1 of 1.248% per month (t = 1.888) for a 2-month sentiment window. [FULL TEXT] — [EFMA PDF](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)

**Recent English-journal papers**
- Hung, W., Lu, C.-C., Yang, J.J., "Market reaction to monthly revenue momentum," Review of Quantitative Finance and Accounting (Springer; published online 21 June 2025; RePEc lists vol. 66(4), 1411-1433, 2026 — volume/year should be confirmed). Uses mandated monthly revenue reports from the Taiwan Stock Exchange; finds positive revenue momentum using year-over-year revenue growth; strong persistence of revenue growth considerably increases revenue-momentum profits, particularly for stocks with high arbitrage costs; prices incorporate monthly revenue information independently of quarterly revenue announcements; results remain strong across subperiods (January, IFRS adoption, sentiment, market return, business cycle). Magnitudes and sample period not verified. [SNIPPET of abstract] — [Springer](https://link.springer.com/article/10.1007/s11156-025-01434-0)
- "The information value of interim accounting disclosures: evidence from mandatory monthly revenue reports" (Review of Quantitative Finance and Accounting, 2021/2022): monthly revenue surprises provide leading information about future earnings growth, but analysts do not fully reflect this information. Authors not verified. [SNIPPET] — [Springer](https://link.springer.com/article/10.1007/s11156-021-00994-1)
- Lai, C.-C., Tsai, W.-H., Lin, Y.-N., Lin, A.Y., "Trading on record-breaking monthly revenue announcements," Finance Research Letters vol. 100 (2026); SSRN working paper posted July 2025. Uses 12 years of one-second intraday data on Taiwan-listed firms. Findings: (i) short-selling at the next day's open after a record-high revenue announcement earns abnormal returns, mainly for stocks that had risen before the announcement (overreaction / intraday reversal); (ii) buying at the close of the announcement day and holding about one month (20 trading days) yields positive returns after transaction costs (underreaction / PEAD-like drift); (iii) institutional net trading reinforces both patterns, and pre-announcement institutional net selling strengthens the short-term reversal and later recovery. Exact sample years, record-high definition and magnitudes not verified. [SNIPPET of abstracts] — [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5345252); [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S154461232600440X)
- Lin, Mei-Chen (2023), "Time-varying MAX preference: Evidence from revenue announcements," Pacific-Basin Finance Journal 80: demand for lottery-like (high-MAX) stocks rises before monthly revenue announcements; high-MAX stocks outperform low-MAX stocks in the (−5, −1) window; robust to institutional ownership, past returns and attention. A search summary attributes 282,220 announcements from TWSE and TPEx to this paper. [ABSTRACT; count is SNIPPET] — [RePEc](https://ideas.repec.org/a/eee/pacfin/v80y2023ics0927538x23001440.html)
- Chang et al. (2025), "Informational Content of Warrant Trading Prior to Interim Monthly-Revenue Report: Evidence From the Taiwan Warrant Market," Journal of Futures Markets 45(10), 1616-1635: pre-announcement abnormal implied-volatility skew of warrants is significantly negatively related to cumulative abnormal stock returns around monthly revenue disclosure; stronger for high-priced stocks, weaker when pre-announcement stock returns already reflect the news. [SNIPPET of abstract] — [RePEc](https://ideas.repec.org/a/wly/jfutmk/v45y2025i10p1616-1635.html)

**Taiwan theses (non-peer-reviewed)**
- 蔡筄洺 (Yao-Ming Tsai), 2021, NTU Graduate Institute of Finance master's thesis,「月營收動能策略再探」(advisor 石百達): proposes information-delay and information-persistence hypotheses for revenue momentum; both supported; monthly revenue helps information flow during the financial-statement gap. No magnitudes in the abstract; full text restricted. [ABSTRACT] — [NTU repository](https://tdr.lib.ntu.edu.tw/handle/123456789/20054?mode=full)
- Thesis「台灣上市(櫃)公司單月營收創新高之宣告效果」: event study, sample 2013-2021; significant positive abnormal reaction both before and after the announcement date for record-high monthly revenue. [SNIPPET] — [Airiti](https://www.airitilibrary.com/Article/Detail/U0002-0705202317354900)
- Thesis「上市櫃公司每月營收宣告對股價之影響」: 1,470 stocks, 2015-2019; daily AR/CAR t-tests and regression of CAR on unexpected revenue. Results not verified. [SNIPPET] — [Airiti](https://www.airitilibrary.com/Article/Detail/U0004-G0107351003)
- A 2014-2016 TWSE event study (search summary; most likely the NSYSU thesis「月營收資訊內涵、投資人情緒與股價報酬之探討」, attribution uncertain) finds year-over-year revenue growth significantly and positively related to cumulative returns, with a larger effect in electronics than in traditional industries. [SNIPPET, attribution uncertain] — [NDLTD record](https://ndltd.ncl.edu.tw/cgi-bin/gs32/gsweb.cgi/login?o=dnclcdr&s=id%3D%22105NSYS5305034%22.&searchmode=basic)
- Other titles located but not opened:「產業營收動能策略」([月旦知識庫](https://lawdata.com.tw/tw/detail.aspx?no=309163));「營收創新之動能策略：台灣股市之證據」(Tamkang thesis, [NDLTD](https://ndltd.ncl.edu.tw/cgi-bin/gs32/gsweb.cgi/login?o=dnclcdr&s=id%3D%22108TKU05304035%22.&searchmode=basic));「月營收資訊和股價報酬之關聯 - 以興櫃股票為例」([Airiti](https://www.airitilibrary.com/Article/Detail/U0016-0209202114090119)).

**Chen, Chen, Hsin and Lee (2014) is a US study — do not attribute to Taiwan**
- Hong-Yi Chen, Sheng-Syan Chen, Chin-Wen Hsin, Cheng-Few Lee, "Does revenue momentum drive or ride earnings or price momentum?", Journal of Banking & Finance 38, 166-185, 2014. Abstract: revenue surprises, earnings surprises and prior returns each carry information not captured by the others; a three-way combined strategy may earn up to 1.44% per month; revenue and earnings surprises together account for about 19% of price momentum. The abstract itself names no country. [ABSTRACT] — [RePEc](https://ideas.repec.org/a/eee/jbfina/v38y2014icp166-185.html)
- A secondary summary of the paper states the sample is "a broad sample of U.S. stocks spanning 1974-2007" and reports a triple-sort hedge return of 1.57% per month before costs (differs from the abstract's 1.44%; possibly a working-paper version). [SECONDARY SUMMARY] — [CXO Advisory](https://www.cxoadvisory.com/?p=2470)
- The authors are Taiwan-affiliated (the open copy is hosted by NYCU), which is the likely source of misattribution. — [NYCU repository link (returned 404 on fetch)](https://ir.lib.nycu.edu.tw/bitstream/11536/23670/1/000329599100012.pdf)

**Practitioner event study (non-peer-reviewed)**
- FinLab blog (dated 2026-05-10, updated October 2026), all 1,700+ TWSE/TPEx stocks, 2010 to April 2026 (196 months), sorted on monthly revenue YoY growth: top 20% vs bottom 20% average subsequent return 1 month +1.56% vs +0.44% (spread +1.13%); 2 months +3.12% vs +0.96% (spread +2.16%); 3 months +4.33% vs +1.49% (spread +2.84%). Marginal spread about 1.03% in days 30-60 and 0.68% in days 60-90. These are cross-sectional averages, not net tradable returns. [PRACTITIONER] — [FinLab](https://finlab.finance/blog/monthly-revenue-drift)

### Inferences
- From Ku (2017) Table 2, the portion of the good-minus-bad CAR that accrues AFTER the day-0 close is 2.4131 − 0.9164 = about 1.50% over days +1 to +10, and after the day +1 close it is 2.4131 − 1.4941 = about 0.92% over days +2 to +10. Since announcements are usually after the close, day +1 is the first tradable session, and much of the day +1 move may occur at the open; the realistically capturable short-window drift for 1996-2011 is therefore on the order of 0.9% to 1.5% long-short (roughly half per leg), before costs.
- Persistence: peer-reviewed abstracts (Ku 2010; Ku 2022) support significance out to 12 months; Ku (2010) finds reversal in months 25-36 for SUS momentum, while Ku (2022) finds no long-run reversal for the record-high signal. The practitioner event study shows the incremental spread shrinking month by month (1.13% → 1.03% → 0.68%).
- There are two distinct and partly opposing effects that claims from memory tend to merge: (a) cross-sectional drift in the direction of the latest revenue surprise (Ku 2010; Fu-Chen; Hung et al.; Lai et al. one-month leg), and (b) overreaction/reversal after STREAKS of good news (Ku 2017) and at the next-day open after record highs for stocks that already ran up (Lai et al.). A "月營收創新高" buyer faces (b) on entry and (a) afterwards.
- The pre-announcement run-up (G−B CAR(−5,−1) = 0.60%, plus the warrant-skew and MAX evidence) means part of the information is in prices before the public release.

### Gaps
- Ku (2010) sample period and monthly return magnitudes not verified (abstract only). Fu and Chen's unconditional SUR4−SUR1 number is in a table that did not extract.
- Whether Fu and Chen (2013) was later published in a journal was not determined.
- Lai et al. (2026): exact sample years, definition of "record-breaking" (all-time vs N-month high), return magnitudes and the transaction-cost model were not readable (SSRN and ScienceDirect blocked).
- Hung, Lu and Yang (2025): sample period and magnitudes not readable (Springer login redirect).
- I found no article on this topic in 財務金融學刊 (Journal of Financial Studies) specifically; the Taiwan-journal evidence located is in 管理學報, 中山管理評論, 證券市場發展季刊 and 管理與系統.
- The Airiti record ID for Ku (2011) encodes pages 19-42, while Ku (2017) cites 28(6): 521-544; the discrepancy (issue-level vs volume-level pagination?) was not resolved.

---

## 3. Does the timing of the monthly revenue announcement (early vs late within the 10-day window) carry information?

### Takeaway
No study was found that tests whether early versus late announcers within the 1st-10th window earn different subsequent returns. What is documented is that the 10th is a deadline rather than the actual date, that using actual dates matters for measurement, and that information leaks into prices (and warrants) before the announcement.

### Cited Findings
- Ku (2017) could identify an actual first-report date for 60.44% of 159,913 announcements (1996-2011); of those, 93.34% were on or before the statutory 10th. Observations without a located date were assigned the 10th (or the last trading day before it if the 10th was a holiday, "assuming the firm chose to announce early"). [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Ku (2017) notes no database at the time recorded actual monthly revenue announcement dates completely, and criticises earlier Taiwan studies for setting day 0 at the 10th. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- February deadlines shift with Lunar New Year (e.g. 15 Feb in 1997 and 2000; 18 Feb 2002; 14 Feb in 2003, 2005, 2008; 11 Feb 2011). [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Pre-announcement drift exists: abnormal returns are significantly positive for good news and negative for bad news on each of days −5 to −1 (G−B CAR(−5,−1) = 0.5985%, t = 9.84). [FULL TEXT] — [Ku 2017, Table 2](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Warrant implied-volatility skew before the announcement predicts announcement-window stock returns (informed trading ahead of the release). [SNIPPET] — [Journal of Futures Markets 2025](https://ideas.repec.org/a/wly/jfutmk/v45y2025i10p1616-1635.html)
- Practitioner backtests typically align the signal to the 10th deadline and trade the next session rather than using each firm's actual date (FinLab: index aligned to the 10th; a FinLab strategy rebalances on the 11th). [PRACTITIONER] — [FinLab three-methods article](https://finlab.finance/blog/python-monthly-revenue-three-methods); [FinLab strategy page](https://finlab.finance/strategies/monthly-revenue-momentum)
- Press explainers say most companies file progressively between the 1st and the 10th. [SNIPPET] — [理財周刊](https://www.moneyweekly.com.tw/ArticleData/Info/article/150373)

### Inferences
- Because a deadline-aligned backtest enters after the 10th while many firms report days earlier, such backtests forgo (and therefore do not measure) the day +1 to day +3 reaction that Ku (2017) shows is the largest part of the post-announcement move. Results from deadline-aligned backtests and actual-date event studies are not directly comparable.
- The analogue of the US "good news early, bad news late" result is plausible for Taiwan but is untested in the sources found; any statement that "late announcers have worse revenue/returns" should be treated as unverified.

### Gaps
- No peer-reviewed or thesis evidence located on early-vs-late announcement timing and returns in Taiwan (searched in Chinese and English).
- Lai et al. (2026) use one-second data around actual announcement times and may contain timing analysis; full text was not accessible.
- The distribution of actual announcement days within the window (how many firms report on day 1-5 vs 6-10) was not found in any source.

---

## 4. Standard post-earnings-announcement drift (SUE) in Taiwan

### Takeaway
Evidence for quarterly-earnings PEAD in Taiwan exists but is thinner and older than the monthly-revenue literature; the located peer-reviewed Taiwan paper shows prices do not fully reflect the implications of current earnings for future earnings, and a thesis reports that more frequent disclosure (including monthly revenue) mitigates PEAD. The only recent magnitude found is from a non-peer-reviewed blog.

### Cited Findings
- 黃瓊慧、廖秀梅、廖益興 (2004),「股價是否充分反應當期盈餘對未來盈餘之意涵－以台灣上市公司之季盈餘序列遵循AR(1)模式為例」(Do Stock Prices Fully Reflect the Implications of Current Earnings for Future Earnings for AR(1) Firms in Taiwan?), pp. 25-56, May 2004 (journal hosted by Tamkang University accounting department; journal name should be confirmed from the Airiti record): announcement-window cumulative abnormal returns are significantly related to current-quarter and lag-4 unexpected earnings, indicating prices do not fully reflect current earnings' implications for future earnings; described as the first Taiwan study to account for firm-level differences in quarterly earnings time-series when testing PEAD. [SNIPPET of abstract] — [Airiti](https://www.airitilibrary.com/Article/Detail/16093895-200405-201311270007-201311270007-25-56); [TKU PDF](http://classic.acc.tku.edu.tw/file/VolIssue/F8-5C-8B-A2-DD-9F-4C-3B-EF-18-42-D6-B5-C8-54-5D.pdf)
- Thesis「比較半年報公告、季報公告與月營收公告對盈餘宣告後股價持續反應的影響」: finds that increasing the frequency of financial reporting mitigates PEAD. [SNIPPET] — [Airiti](https://www.airitilibrary.com/Article/Detail/U0017-0610201511223509)
- Ku (2010) controls for earnings surprise and finds sales momentum survives, and reports that sales momentum and earnings momentum are related; Ku (2011) is devoted to earnings and sales momentum jointly. [ABSTRACT] — [Airiti, Ku 2010](https://www.airitilibrary.com/Article/Detail/02559838-201006-201007050074-201007050074-267-289)
- A multi-country working paper (HKUST IEMS WP 2015-17, "Post-Earnings-Announcement Drift in Global Markets: Evidence from an Information Shock") includes Taiwan in its benchmark sample. Taiwan-specific numbers not extracted. [SNIPPET] — [HKUST IEMS](https://iems.ust.hk/assets/publications/working-papers-2015/iemswp2015-17.pdf)
- Practitioner blog (Trading Studio, dated 13 Jan 2026; backtest corrected 2026-08-29): 16,406 earnings events on TWSE and TPEx, 2000-2025, market cap above TWD 10 billion; surprise = (actual EPS − estimated EPS)/|estimate| (analyst-consensus based, not time-series SUE). Abnormal return versus TAIEX from next-day close to T+63: beats +0.85% (t = 4.07), misses −1.68% (t = −9.72); quintiles from −3.13% (worst misses) to +1.41% (biggest beats), Q5−Q1 = +4.55 percentage points. Gross of costs; the author says meaningful coverage starts around 2014; no sub-period or size split. [PRACTITIONER] — [Trading Studio](https://blog.tradingstudio.finance/pead-taiwan/)
- Structural reason PEAD is harder to isolate in Taiwan: before 2010, Q1 and prior-year annual earnings were released at nearly the same time (30 April) and no earnings were released between 31 October and 30 April, so monthly revenue pre-empts much of the earnings news. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Monthly revenue surprises lead future earnings growth and analysts do not fully incorporate them. [SNIPPET] — [RQFA 2021](https://link.springer.com/article/10.1007/s11156-021-00994-1)

### Inferences
- In Taiwan the monthly revenue release is the dominant scheduled fundamental news; quarterly-earnings drift is plausibly smaller and more concentrated in the margin/earnings-quality component that revenue does not reveal. This is consistent with, but not proven by, the sources above.
- The blog's asymmetric result (misses drift more than beats) is the mirror image of the Fu-Chen finding that the revenue anomaly is driven mainly by the bad-news leg; both imply the tradable edge sits on the short side, which is the harder side to implement in Taiwan.

### Gaps
- No recent (post-2015) peer-reviewed Taiwan paper with a classic decile SUE long-short return was located.
- Ku (2011) magnitudes not verified.
- "Foreign vs domestic investors and the post-announcement drift" (International Journal of Managerial Finance 7(3), 2011) surfaced in search; whether it uses Taiwan data and what it finds was not verified.

---

## 5. Have Taiwan momentum / revenue-drift profits decayed in 2015-2026? Practitioner evidence, crowding, and after-cost performance

### Takeaway
No peer-reviewed study was found that documents post-publication decay of the Taiwan revenue-drift effect; the one recent academic abstract that speaks to it says the effect is robust across subperiods. Practitioner backtests through October 2026 show revenue-signal portfolios earning MORE in raw terms after 2018 than before, but failing to beat a buy-and-hold 0050 (with dividends) on a risk-adjusted, after-cost basis, with the YoY-growth version falling behind 0050 on Sharpe in the 2018-2026 half. Direct evidence on crowding was not found.

### Cited Findings

**Academic**
- Hung, Lu and Yang (2025): revenue momentum "remains strong" across subperiods defined by January, IFRS adoption, sentiment, market return and business cycle. [SNIPPET] — [Springer](https://link.springer.com/article/10.1007/s11156-025-01434-0)
- Lai et al. (2026), with a 12-year intraday sample: one-month post-record-high drift still yields positive returns after transaction costs. [SNIPPET] — [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5345252)
- A 2013-2021 thesis still finds significant positive abnormal returns around record-high monthly revenue announcements. [SNIPPET] — [Airiti](https://www.airitilibrary.com/Article/Detail/U0002-0705202317354900)
- Non-Taiwan comparator (US): McLean and Pontiff (2016, Journal of Finance 71(1)) find anomaly portfolio returns are 26% lower out-of-sample and 58% lower post-publication across 97 predictors. — [DOI](https://doi.org/10.1111/jofi.12365)

**FinLab — YoY-growth drift strategy [PRACTITIONER]** — [FinLab, monthly-revenue-drift](https://finlab.finance/blog/monthly-revenue-drift)
- Costs: finlab `sim()` defaults = 0.1425% commission each way (undiscounted) and 0.3% transaction tax on sells; no slippage modelled.
- Backtest 2011-01 to 2026-05, monthly rebalance:
  - 0050 baseline: CAGR 16.18%, Sharpe 0.80, max drawdown −33.96%.
  - Iter 1, pure YoY top 30: CAGR 8.73%, Sharpe 0.43, MDD −38.16% (loses to 0050).
  - Iter 2, plus liquidity and price filters: CAGR 0.14%, Sharpe 0.07, MDD −51.07%.
  - Iter 3, YoY between 30% and 100%, YoY positive 3 consecutive months, 20-day average volume above 1,000 lots, price above NT$10, top 30 by YoY (average 11.6 holdings): CAGR 17.58%, Sharpe 0.66, MDD −47.16%.
- October 2026 re-run of Iter 3 (2011-01-28 to 2026-10-27): strategy 17.7% annualised, daily Sharpe 0.73, versus 0050 with dividends 16.4%, Sharpe 0.93.
  - First half (2011-01-28 to 2018-12-12): strategy 8.7% annualised, Sharpe 0.46; 0050 5.5%, Sharpe 0.43.
  - Second half (2018-12-13 to 2026-10-27): strategy 27.4% annualised, Sharpe 0.97; 0050 28.4%, Sharpe 1.30.
  - Neighbouring parameters: 0 of 9 parameter sets beat 0050 on daily Sharpe.
- Cost drag: without costs 24.6% annualised (Sharpe 0.94, MDD −45.5%); with default costs 17.7% (Sharpe 0.73, MDD −47.2%).
- The article's own conclusion: a YoY-only stock-selection strategy cannot keep up with 0050 on a risk-adjusted basis. It also states, without a measured basis, that anomalies typically decay about 30% after wide adoption and that Taiwan's revenue PEAD is "3-5x the US" (labelled by the article as qualitative inference).

**FinLab — three/five monthly-revenue signals [PRACTITIONER]** — [FinLab, python-monthly-revenue-three-methods](https://finlab.finance/blog/python-monthly-revenue-three-methods)
- Originally published 2020-07-22, updated 2026-10; backtest 2012-01 to 2026-06; signals aligned to the 10th, trade next session; all qualifying stocks equal-weighted; costs as above; 0050 benchmark is NOT charged costs.
- Signals: 均線法 = 3-month average revenue above 12-month average; 創新高法 = monthly revenue equals its 24-month rolling maximum; 成長法 = 4-month smoothed revenue rising 5 consecutive months.
- Full period (CAGR / daily Sharpe / MDD): 均線法 18.95% / 0.95 / −35.68% (avg 234.8 holdings); 創新高法 19.03% / 0.86 / −38.14% (avg 55.2 holdings); 成長法 21.07% / 0.93 / −42.02% (avg 54.4 holdings); MoM>0 9.77% / 0.56 / −38.33%; YoY>0 16.56% / 0.85 / −37.58%; 0050 with dividends 19.44% / 1.10 / −33.96%. All five signals have a lower daily Sharpe than 0050.
- Sub-period annualised returns (2012-2017 / 2018-2021 / 2022-2026): 創新高法 7.38% / 28.71% / 27.51%; 成長法 8.78% / 26.22% / 34.83%; 均線法 12.02% / 23.97% / 24.23%; YoY>0 12.33% / 19.89% / 19.45%; MoM>0 3.53% / 14.07% / 14.64%; 0050 11.90% / 19.24% / 30.42%. The article states that the excess return of revenue signals is concentrated after 2018, and that in 2012-2017 the record-high and growth methods lagged 0050.
- Robustness re-run to 2026-10-27 for 成長法: 0 of 9 neighbouring parameter sets beat 0050 on daily Sharpe (original parameters 0.90 vs 0050 1.06); first half (2012-01-10 to 2019-06-04) strategy Sharpe 0.29 vs 0050 0.72; second half (2019-06-04 to 2026-10-27) strategy 1.40 vs 0050 1.32; Sharpe without costs 1.04 vs 0.90 with costs.
- The article treats 2022 onward as post-publication for the 成長法 parameters (published July 2020) and reports no failure to date, while conceding the period is a strong bull market and that the data cannot say whether the lead survives a bear market.

**FinLab — concentrated momentum + revenue filter [PRACTITIONER]** — [FinLab strategy page](https://finlab.finance/strategies/monthly-revenue-momentum)
- Top 10 stocks by 5-day return, price above 20/60/120-day moving averages, 3-month average revenue above 12-month average; rebalanced on the 11th; 10% stop-loss; default costs. 2015-02-11 to 2026-11-23: CAGR 44.3%, daily Sharpe 1.39, MDD −35.5%; 0050 with dividends over the same period 18.2%, Sharpe 0.96, MDD −34.0%. The page's summary paragraph gives different figures (46.5%, Sharpe 1.44; 0050 20.4%, 1.07) without explanation. No yearly breakdown, no slippage, no capacity estimate.
- A search summary of a related FinLab article reports the simple record-high signal at about 22.90% annualised, calling the signal useful but too loose (one-off large orders and low-base stocks get selected), and reports that one strategy article's "three robustness checks did not pass" when re-run to October 2026. [SNIPPET] — [FinLab blog index result](https://finlab.finance/blog/monthly-revenue-momentum)

**TEJ factor research [PRACTITIONER]** — [TEJ, Monthly Revenue Information part 2](https://www.tejwin.com/en/insight/monthly-revenue-info-part2/)
- Dated 2026-09-02; sample January 2015 to June 2026; Taiwan-listed universe; top-50 equal-weight portfolios; returns stated net of commissions and taxes only.
- Annualised return / Sharpe: SURPS3MTA (monthly revenue surprise factor; power "concentrates in extreme deciles") 23.51% / 1.232; REVOPY (a revenue factor, not defined on the page) 6.85% / 0.509; MOM52WH (52-week-high price momentum) 19.14% / 1.386; SURPS+MOM 28.52% / 1.647; triple-factor 26.06% / 1.779; benchmark 19.32% / 1.093.
- Annualised trading cost ranges from 1.17% (REVOPY) to 4.13% (MOM52WH); triple-factor 2.74%; one-way annual turnover 1.96 to 7.07.

**Statutory cost arithmetic**
- Commission 0.1425% per side and transaction tax 0.3% on sells are the defaults used by the practitioner backtests above. [PRACTITIONER] — [FinLab](https://finlab.finance/blog/monthly-revenue-drift)

### Inferences
- A full-price round trip costs 0.1425% × 2 + 0.3% = 0.585%. A monthly-rebalanced strategy with full turnover would pay about 7% a year, which matches the FinLab no-cost vs with-cost gap (24.6% vs 17.7%, about 6.9 points). Against that, the practitioner event-study top-quintile advantage is about 1.13% in the first month and the academic short-window G−B drift after day +1 is about 0.9% (half per leg): a long-only capture of the first month's edge is of the same order as the round-trip cost, so net profitability depends on holding longer than one month, on commission discounts, and on turnover control.
- The practitioner sub-period evidence does not show "decay" in the simple sense: raw returns of revenue signals rose after 2018. What it shows is that (i) the edge versus a cap-weighted benchmark is unstable across halves, (ii) the pure YoY signal went from ahead of 0050 on Sharpe in 2011-2018 to behind it in 2018-2026, and (iii) no parameter neighbourhood beats 0050 risk-adjusted. Since 0050 was driven by TSMC and large-cap AI names in 2023-2026 while equal-weighted revenue portfolios tilt small/mid-cap, part of this is a benchmark/size-tilt effect rather than alpha decay; the sources do not separate the two.
- The widely available tooling (vendor factors from TEJ, packaged FinLab strategies, dedicated data vendors and scrapers for the 10th-of-month release) indicates the signal is common knowledge among Taiwan retail quants and institutions, but none of the sources quantifies crowding (e.g. order imbalance, day +1 gap size over time, or shrinking drift by year).
- Lai et al.'s finding that shorting at the next-day open after record-high revenue is profitable for stocks that already ran up is the closest peer-reviewed evidence consistent with a crowded "buy the record-high" trade: buyers at the open overpay, and the drift accrues only from the announcement-day close onward.
- Momentum decay cannot be assessed in the usual way because the unconditional effect was never there in the academic samples; recent practitioner results showing strong 52-week-high and short-horizon momentum in 2015-2026 (TEJ MOM52WH Sharpe 1.386; FinLab 5-day momentum) coincide with a persistent bull market, the regime in which Lin et al. (2016) find Taiwan momentum works.

### Gaps
- No peer-reviewed Taiwan study with an explicit pre/post-publication or year-by-year decay test of revenue drift or momentum was found.
- No broker quant report, and nothing from 財報狗 (Statementdog), was located that reports performance of 月營收創新高 strategies; all practitioner evidence here is from FinLab, TEJ and one blog, each of which sells related products.
- No direct measurement of crowding was found.
- Whether the day +1 announcement reaction has grown relative to subsequent drift over time (a standard sign of faster incorporation) is untested in the sources; Ku (2017) ends in 2011.
- The practitioner backtests do not model slippage, price-limit lock-ups, or capacity, and benchmark comparisons charge costs to the strategy but not to 0050.

---

## 6. Which firm characteristics make the drift stronger (small cap, low analyst coverage, low institutional ownership, high retail ownership)?

### Takeaway
Direct Taiwan evidence is limited: the drift is reported to be stronger for stocks with high arbitrage costs and tighter short-sale constraints and on the bad-news side, while the one paper that tested retail concentration found the sentiment-conditioned effect did NOT differ across levels of retail ownership. Claims that Taiwan revenue drift is concentrated in small caps or low-analyst-coverage stocks could not be verified from the sources opened.

### Cited Findings
- Revenue-momentum profits are considerably larger when revenue growth is persistent, "particularly for stocks with high arbitrage costs." [SNIPPET] — [Hung, Lu, Yang, RQFA 2025](https://link.springer.com/article/10.1007/s11156-025-01434-0)
- The sentiment-driven return difference following revenue surprises is greater among stocks with a higher level of short-sale constraints, yet "remains consistent across stocks with various levels of concentrations of retail investors"; the authors split on institutional ownership (50% threshold), price, book-to-market and size as retail-concentration proxies and conclude the sentiment effect is not confined to retail-dominated stocks. [FULL TEXT] — [Fu & Chen 2013](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- The conditional revenue anomaly comes primarily from the response to bad revenue news (short leg). [FULL TEXT] — [Fu & Chen 2013](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_Submission_Fu_Chen_15May2013.pdf)
- Ku (2010): the SUS long-short return survives controls for exchange (TWSE vs TPEx), industry, size, turnover and book-to-price; the abstract does not say in which groups it is larger. [ABSTRACT] — [Airiti](https://www.airitilibrary.com/Article/Detail/02559838-201006-201007050074-201007050074-267-289)
- Ku (2017) did not split by firm type and explicitly leaves to future research how stocks of different size and different investor types (institutions vs retail) respond to revenue streaks. [FULL TEXT] — [Ku 2017](https://mgtr.cm.nsysu.edu.tw/Upload/Journal/131/M5a1e65b99ea1c/131_M5a1e65b99ea1c_Full.pdf)
- Institutional trading amplifies rather than corrects the patterns around record-high revenue: institutional net trading reinforces both the overreaction and the underreaction, and pre-announcement institutional net selling strengthens the short-term reversal and the subsequent recovery. [SNIPPET] — [Lai et al. 2026](https://www.sciencedirect.com/science/article/abs/pii/S154461232600440X)
- Industry: a 2014-2016 TWSE event study finds revenue-growth information affects cumulative returns more in electronics than in traditional industries. [SNIPPET, attribution uncertain] — [NDLTD record](https://ndltd.ncl.edu.tw/cgi-bin/gs32/gsweb.cgi/login?o=dnclcdr&s=id%3D%22105NSYS5305034%22.&searchmode=basic)
- Analysts do not fully reflect monthly revenue surprises in their forecasts of future earnings growth. [SNIPPET] — [RQFA 2021](https://link.springer.com/article/10.1007/s11156-021-00994-1)
- Attention: momentum profits in Taiwan concentrate in stocks attracting more investor attention (price momentum, not revenue drift). [ABSTRACT] — [Lin et al. 2016](https://ideas.repec.org/a/eee/pacfin/v38y2016icp59-75.html)
- Practitioner note: adding a liquidity filter (20-day volume above 1,000 lots) and a price filter to a pure YoY top-30 screen cut CAGR from 8.73% to 0.14% in one backtest, i.e. the raw YoY ranking's return came from less liquid names; the article discusses small-cap noise and large-cap base effects only qualitatively. [PRACTITIONER] — [FinLab](https://finlab.finance/blog/monthly-revenue-drift)

### Inferences
- "High arbitrage costs" in Hung et al. is normally proxied by idiosyncratic volatility, illiquidity, small size and low price, so the result is directionally consistent with stronger drift in small, illiquid stocks; but the specific proxies used were not verified, so "stronger in small caps" should be stated as an inference, not a finding.
- The short-sale-constraint and bad-news-leg results imply a meaningful share of the documented long-short profit is not capturable by a long-only investor.
- The FinLab filter result is consistent with the edge residing in illiquid names where stated backtest returns are least achievable.

### Gaps
- No Taiwan result located on analyst coverage as a moderator of revenue drift.
- No verified size-sorted or institutional-ownership-sorted drift magnitudes for Taiwan revenue signals (Hung et al. full text and Ku 2010 full text not accessible).
- No evidence located on high retail ownership / day-trading intensity as a moderator beyond Fu and Chen's null result for the sentiment-conditioned effect.
