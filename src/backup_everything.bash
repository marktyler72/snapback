#!/bin/bash
/usr/bin/python3 /backup/snapback.py --node=bashful --src_dir=/etc
/usr/bin/python3 /backup/snapback.py --node=grumpy --src_dir=/etc
/usr/bin/python3 /backup/snapback.py --node=jellyfin --src_dir=/etc
/usr/bin/python3 /backup/snapback.py --filter=/backup/user_files.filter --node=grumpy --src_dir=/mnt/userdata/mat_store
/usr/bin/python3 /backup/snapback.py --filter=/backup/user_files.filter --node=grumpy --src_dir=/home/tylerm
/usr/bin/python3 /backup/snapback.py --node=jellyfin --src_dir=/media/jellyfin
