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
