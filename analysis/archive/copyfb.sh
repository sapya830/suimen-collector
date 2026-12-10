#!/bin/bash
pkill -f analysis/archive/resid_prep
mkdir -p ~/fb
cp /mnt/c/Users/saqya/suimen-collector/archive/features_base.db ~/fb/features_base.db.tmp && mv ~/fb/features_base.db.tmp ~/fb/features_base.db
echo copied > ~/fb/copy.done
