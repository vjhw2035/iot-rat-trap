#!/bin/bash
# Mac: run from the Terminal app (double-click). Args via BLE_ARGS, e.g. BLE_ARGS="baseline".
cd "$(dirname "$0")"
{ date; ~/.venvs/board_kit/bin/python ble_test.py ${BLE_ARGS:-3 3}; echo "exit=$?"; } 2>&1 | tee ble_test_result.txt
