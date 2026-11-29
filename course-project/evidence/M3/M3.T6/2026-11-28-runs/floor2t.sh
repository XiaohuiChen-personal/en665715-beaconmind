#!/bin/bash
# Transit back to about 2.8 m from the 295 cm wall: turn round (6 x left 30), 6 x FORWARD_25 north, turn back (6 x right 30), measure.
OUT=~/bm-scratch/floor2-T.log; source ~/bm-scratch/floor2_lib.sh
for i in 1 2 3 4 5 6; do mv1 TURN_LEFT_30 || exit 3; done
for i in 1 2 3 4 5 6; do mv1 FORWARD_25 || exit 3; done
for i in 1 2 3 4 5 6; do mv1 TURN_RIGHT_30 || exit 3; done
meas T1
echo "TRANSIT DONE" | tee -a $OUT
