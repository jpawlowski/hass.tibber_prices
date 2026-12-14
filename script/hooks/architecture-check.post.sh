# shellcheck shell=bash
# script/hooks/architecture-check.post.sh: Keep the period calculation on the time service's clock and zone
#
# Sourced by script/architecture-check, which script/lint and script/lint-check run. The rule and why Ruff does not
# carry it: script/hooks/period_handlers_clock.py.

log_header "Checking that the period calculation reads time from the time service"
python3 script/hooks/period_handlers_clock.py
