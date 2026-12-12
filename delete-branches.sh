#!/bin/sh
# Deletes the stale branches listed in branches-to-delete.txt (name + tip sha; restore one with
# `git push origin <sha>:refs/heads/<name>`). Run from a clone of anlonlt/board on your computer.
cut -d' ' -f1 branches-to-delete.txt | xargs -n 40 git push origin --delete
