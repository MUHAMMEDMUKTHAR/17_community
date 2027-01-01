## 17.0.1.9.0 - 2027-01-02
### Added
- Dashboard: the total investment, and what each partner has invested

## 17.0.1.8.0 - 2027-01-02
### Added
- A warning when a rate is more than 15% away from the last one (or, before
  the first conversion, outside 15 to 40). The rate can still be saved

## 17.0.1.7.1 - 2027-01-02
### Fixed
- Users without an email address could not save changes
- The same profit could be withdrawn twice by two people at the same moment
- Names and descriptions of only spaces, and an INR investment with the rate
  the wrong way round (0.04), were accepted
- Amounts are kept with two decimals
- Large amounts ran out of their box on phones

## 17.0.1.7.0 - 2027-01-02
### Added
- The history below a trade, partner or loan records every change: what a new
  record started with, notes, phone, email, active, status, profit, expected
  rate, currencies, notes on lines and the partner shares of open trades
### Changed
- The history follows the design of the dashboard

## 17.0.1.6.0 - 2027-01-02
### Added
- Rupees still to convert: the total and the trades on the dashboard, a
  highlighted figure in the trade, a line on the trade cards and a
  "Still to Convert" filter

## 17.0.1.5.0 - 2027-01-01
### Added
- One Next button in the trade that asks for the purchase, the sale or the
  conversion and takes the trade to its next stage
### Changed
- Forms, lists and cards follow the design of the dashboard
- The dirham is shown as "AED 1,000.00" in this database

## 17.0.1.4.2 - 2027-01-01
### Changed
- The amount of a conversion can be entered again, to convert in parts. It
  starts with what is left
- Cancelled trades stay in the list with a red label and cannot be deleted

## 17.0.1.4.1 - 2027-01-01
### Changed
- The description of a sale is back, as an optional field

## 17.0.1.4.0 - 2027-01-01
### Added
- Cancel Trade for open trades. A cancelled trade counts nowhere and can be
  set back to open
### Changed
- Conversion: only the rate is entered, the amount is what is left to convert
- Sales have no description
- The dashboard shows profit of closed trades only, no expected profit
- Trades and loans are no longer linked
### Upgrade
Run `-u msr_partner_trade`. The trade stored on existing loans is dropped.

## 17.0.1.3.1 - 2027-01-01
### Changed
- The For Trade field is removed from the loan form

## 17.0.1.3.0 - 2027-01-01
### Added
- Make Inactive: pays back the investment, the profit and the loans of a
  partner in one step; losses are deducted. A partner with open trades is
  marked as leaving until those trades close
- Add Investment button and the share % history of each partner
### Changed
- The Partner Shares tab is removed from the trade
### Upgrade
Run `-u msr_partner_trade`. No data is changed.

## 17.0.1.2.1 - 2027-01-01
### Fixed
- The dashboard could not be scrolled

## 17.0.1.2.0 - 2027-01-01
### Added
- Loans: lender (a partner or someone else), care of, amount in AED or INR,
  return date, repayments and overdue warning. Loans count in the cash, not in
  the profit share
- Dashboard as the first screen, built for phones
### Upgrade
Run `-u msr_partner_trade`. No data is changed.

## 17.0.1.1.0 - 2027-01-01
### Changed
- Profit withdrawals and reinvestment per partner, with the profit balance
- Open trades show an expected profit; the profit is set when a trade closes
- Cash available (AED), with a warning when trades use more than that
- Status follows the data: Purchase, Sold, Converting, Ready to Close, Closed
- Line, investment and withdrawal changes are logged in the chatter
- A sale or conversion cannot be dated before the purchase
- Card layouts for phones
### Upgrade
Run `-u msr_partner_trade`. Profit of open trades is recalculated.
