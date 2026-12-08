"""Data quality checks. Each check returns (check_id, description, status, detail).

PASS means the rule holds. WARN means the data is usable but has a known issue that the
dashboard and README explain. FAIL means the build should not be trusted.
"""

from __future__ import annotations

from datetime import date

EXPECTED_SECTORS = 43


def _one(con, sql):
    return con.execute(sql).fetchone()


def run_checks(con, today: date | None = None) -> list[tuple[str, str, str, str]]:
    today = today or date.today()
    out = []

    def add(check_id, description, ok, detail, warn=False):
        status = "PASS" if ok else ("WARN" if warn else "FAIL")
        out.append((check_id, description, status, detail))

    months, min_m, max_m = _one(
        con, "SELECT COUNT(DISTINCT data_month), MIN(data_month), MAX(data_month) FROM fact_credit_monthly"
    )
    expected = (max_m.year - min_m.year) * 12 + max_m.month - min_m.month + 1
    add("C01", "Every month between the first and last release is present", months == expected,
        f"{months} of {expected} months, {min_m:%b %Y} to {max_m:%b %Y}")

    bad = _one(con, f"""SELECT COUNT(*) FROM (SELECT data_month FROM fact_credit_monthly
                GROUP BY 1 HAVING COUNT(*) <> {EXPECTED_SECTORS})""")[0]
    add("C02", f"Each release has all {EXPECTED_SECTORS} sector lines", bad == 0, f"{bad} releases with missing or extra lines")

    dup = _one(con, """SELECT COUNT(*) FROM (SELECT data_month, sector_code FROM fact_credit_monthly
                GROUP BY 1, 2 HAVING COUNT(*) > 1)""")[0]
    add("C03", "One row per month and sector (no duplicates)", dup == 0, f"{dup} duplicate keys")

    neg = _one(con, """SELECT COUNT(*) FROM fact_credit_monthly
               WHERE outstanding_cr IS NULL OR outstanding_cr < 0
                  OR year_ago_outstanding_cr IS NULL OR year_ago_outstanding_cr < 0""")[0]
    add("C04", "No missing or negative amounts", neg == 0, f"{neg} bad values")

    gap = _one(con, """
        SELECT MAX(ABS(i.outstanding_cr - f.outstanding_cr - n.outstanding_cr))
        FROM fact_credit_monthly i
        JOIN fact_credit_monthly f ON f.data_month = i.data_month AND f.sector_code = 'II'
        JOIN fact_credit_monthly n ON n.data_month = i.data_month AND n.sector_code = 'III'
        WHERE i.sector_code = 'I'""")[0]
    add("C05", "Bank credit = food credit + non-food credit", gap <= 2, f"largest gap Rs {gap} crore (rounding allows 2)")

    def child_sum(parent, children, label, tol_pct):
        worst = _one(con, f"""
            SELECT MAX(ABS(p.outstanding_cr - c.total) * 100.0 / p.outstanding_cr)
            FROM fact_credit_monthly p
            JOIN (SELECT data_month, SUM(outstanding_cr) AS total FROM fact_credit_monthly
                  WHERE sector_code IN ({','.join(repr(c) for c in children)}) GROUP BY 1) c
              ON c.data_month = p.data_month
            WHERE p.sector_code = '{parent}'""")[0]
        return worst

    w = child_sum("2", ["2.1", "2.2", "2.3"], "industry", 0.1)
    add("C06", "Industry = micro and small + medium + large", w < 0.1, f"worst gap {w:.3f}%")
    w = child_sum("4", [f"4.{i}" for i in range(1, 10)], "personal", 0.1)
    add("C07", "Personal loans = sum of its 9 lines", w < 0.1, f"worst gap {w:.3f}%")
    w = child_sum("3", [f"3.{i}" for i in range(1, 11)], "services", 0.1)
    add("C08", "Services = sum of its 10 lines", w < 0.1, f"worst gap {w:.3f}%")

    w = _one(con, """
        SELECT MIN((n.outstanding_cr - s.total) * 100.0 / n.outstanding_cr),
               MAX((n.outstanding_cr - s.total) * 100.0 / n.outstanding_cr)
        FROM fact_credit_monthly n
        JOIN (SELECT data_month, SUM(outstanding_cr) total FROM fact_credit_monthly
              WHERE sector_code IN ('1','2','3','4') GROUP BY 1) s USING (data_month)
        WHERE n.sector_code = 'III'""")
    add("C09", "Sector lines cover 93-97% of non-food credit every month", 3.0 <= w[0] and w[1] <= 7.0,
        f"sectors miss {w[0]:.1f}% to {w[1]:.1f}% of non-food credit. RBI's sector data come from 41 banks "
        "with about 95% of non-food credit, so a steady gap of about 5% is expected")

    # Restatement: the year-ago number in a release should equal the number first
    # published for that date. Large gaps mean RBI or a bank reclassified the line.
    rs = con.execute("""
        SELECT n.sector_code, n.sector_name, n.data_month, o.outstanding_cr AS first_published,
               n.year_ago_outstanding_cr AS restated,
               ROUND(100.0 * (n.year_ago_outstanding_cr - o.outstanding_cr) / o.outstanding_cr, 1) AS pct
        FROM fact_credit_monthly n
        JOIN fact_credit_monthly o
          ON o.sector_code = n.sector_code AND o.as_of_date = n.year_ago_date
        WHERE n.level > 0
          AND ABS(n.year_ago_outstanding_cr - o.outstanding_cr) > 0.05 * o.outstanding_cr
          AND o.outstanding_cr > 5000
        ORDER BY ABS(pct) DESC""").fetchall()
    pairs = _one(con, """SELECT COUNT(*) FROM fact_credit_monthly n JOIN fact_credit_monthly o
                 ON o.sector_code = n.sector_code AND o.as_of_date = n.year_ago_date""")[0]
    detail = f"{len(rs)} of {pairs} comparable values restated by more than 5%"
    if rs:
        top = rs[0]
        detail += f"; largest: {top[1]} for {top[2]:%b %Y} release, {top[5]}%"
    add("C10", "Year-ago values match what was first published (within 5%)", not rs, detail, warn=True)

    outl = con.execute("""SELECT sector_name, data_month, yoy_growth_pct FROM fact_credit_monthly
                          WHERE ABS(yoy_growth_pct) > 50 AND year_ago_outstanding_cr > 5000
                          ORDER BY ABS(yoy_growth_pct) DESC""").fetchall()
    names = sorted({r[0] for r in outl})
    add("C11", "No year-on-year growth above 50% on lines over Rs 5,000 crore", not outl,
        f"{len(outl)} rows: {', '.join(names)}" if outl else "none", warn=True)

    merger = _one(con, "SELECT COUNT(*) FROM fact_credit_monthly WHERE hdfc_merger_in_growth")[0]
    add("C12", "No growth rate mixes pre- and post-HDFC merger numbers", merger == 0,
        f"{merger} rows; all year-ago dates are after 1 July 2023")

    lag = (today - max_m).days
    add("C13", "Latest credit data is no more than 75 days old", lag <= 75,
        f"latest month {max_m:%b %Y}, {lag} days before {today:%d %b %Y}", warn=True)

    bad = _one(con, """SELECT COUNT(*) FROM fact_npa_bank_group
               WHERE ABS(100.0 * gross_npa_cr / gross_advances_cr - gnpa_ratio_pct) > 0.15""")[0]
    add("N01", "Gross NPA ratio matches gross NPA / gross advances", bad == 0, f"{bad} rows off by more than 0.15 pp")

    bad = _one(con, """SELECT COUNT(*) FROM fact_npa_bank_group
               WHERE net_npa_cr > gross_npa_cr OR gross_npa_cr < 0 OR gross_advances_cr <= 0""")[0]
    add("N02", "Net NPA never exceeds gross NPA, amounts positive", bad == 0, f"{bad} bad rows")

    w = _one(con, """
        SELECT MAX(ABS(s.gross_npa_cr - g.total) * 100.0 / s.gross_npa_cr)
        FROM fact_npa_bank_group s
        JOIN (SELECT fiscal_year, SUM(gross_npa_cr) total FROM fact_npa_bank_group
              WHERE bank_group <> 'Scheduled Commercial Banks' GROUP BY 1) g USING (fiscal_year)
        WHERE s.bank_group = 'Scheduled Commercial Banks' AND s.year_end_march >= 2019""")[0]
    add("N03", "Bank groups add up to all scheduled commercial banks (within 1%)", w < 1.0,
        f"worst gap {w:.2f}% (from 2018-19, when small finance banks start)")

    rec = _one(con, """
        SELECT h.gross_npa_cr, t.total_gnpa_cr
        FROM fact_npa_bank_group h JOIN fact_npa_sector_mix t
          ON t.bank_group = h.bank_group AND t.year_end_march = h.year_end_march
        WHERE h.bank_group = 'Scheduled Commercial Banks' AND h.year_end_march = 2025""")
    diff = 100.0 * (rec[0] - rec[1]) / rec[0]
    add("N04", "Two RBI NPA tables agree on total gross NPA for March 2025 (within 1%)", abs(diff) < 1.0,
        f"Handbook Rs {rec[0]:,} crore vs Trend and Progress Rs {rec[1]:,} crore ({diff:.1f}%). "
        "The second table covers domestic operations only, so it is lower", warn=True)

    # FSR sector NPAs: the newest report's bar readings against values printed in the older one.
    pairs = con.execute("""
        SELECT n.category, n.bank_group, n.period, n.gnpa_ratio_pct, o.gnpa_ratio_pct, o.source
        FROM stg_fsr_readings n JOIN stg_fsr_readings o
          ON n.panel = o.panel AND n.category = o.category AND n.bank_group = o.bank_group AND n.period = o.period
        WHERE n.report = 'FSR June 2026' AND o.report = 'FSR December 2025' AND n.panel <> 'sector_share'""").fetchall()
    off = [p for p in pairs if abs(p[3] - p[4]) > 0.15]
    detail = f"{len(pairs) - len(off)} of {len(pairs)} overlapping values agree within 0.15 pp"
    if off:
        detail += "; differ: " + "; ".join(f"{p[0]} ({p[1]}, {p[2]}) {p[4]} then {p[3]}" for p in off[:3])
    add("S01", "Two FSR reports agree on the half-years they share (within 0.15 pp)", not off, detail, warn=True)

    bad = _one(con, "SELECT COUNT(*) FROM fact_npa_fsr WHERE gnpa_ratio_pct < 0 OR gnpa_ratio_pct > 30")[0]
    add("S02", "FSR GNPA ratios are between 0% and 30%", bad == 0, f"{bad} rows outside")

    sh = con.execute("""SELECT half_year, SUM(share_of_gnpa_pct) FROM fact_npa_fsr
                        WHERE share_of_gnpa_pct IS NOT NULL GROUP BY 1""").fetchall()
    worst = max(abs(100 - t) for _, t in sh)
    add("S03", "Sector shares of gross NPAs add up to about 100% (within 1 pp)", worst <= 1.0,
        "; ".join(f"{h}: {t:.1f}%" for h, t in sorted(sh)))

    agri = con.execute("""SELECT gnpa_ratio_pct FROM fact_npa_fsr WHERE breakdown = 'Broad sector'
                          AND bank_group = 'All SCBs' AND half_year = 'Mar-25' ORDER BY category""").fetchall()
    allv = _one(con, "SELECT gnpa_ratio_pct FROM fact_npa_bank_group WHERE bank_group = 'Scheduled Commercial Banks' AND year_end_march = 2025")[0]
    lo, hi = min(a[0] for a in agri), max(a[0] for a in agri)
    add("S04", "Handbook all-bank GNPA ratio for March 2025 sits between the FSR sector ratios", lo <= allv <= hi,
        f"Handbook {allv}% vs FSR sectors {lo}% to {hi}%")
    return out
