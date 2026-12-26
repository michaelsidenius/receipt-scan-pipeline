#!/bin/sh
# For the scan button: the script that scanbd starts, for example as
# /etc/scanbd/scripts/receiptscan.sh. scanbd names the scanner in SCANBD_DEVICE.
exec /usr/bin/receiptscan --syslog scan
