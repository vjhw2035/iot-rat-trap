#!/bin/bash
cd "$(dirname "$0")"
{ date; ~/.venvs/board_kit/bin/python ble_test.py 3 3; echo "exit=$?"; } 2>&1 | tee ble_test_result.txt
