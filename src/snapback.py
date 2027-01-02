#! /usr/bin/python
# snapback.py - Backup program using rsync.
# The basic strategy is to use rsync to copy the files to a temporary directory (in_progress) and then once 
# the copy completes successfully move the directory to a name reflecting the date and time of the backup. 
# The rsync uses hardlinks to minimise the space used by multiple backups.
#
# Backups are pruned if they are more than 30 days old, keeping one per month.

import typing
import logging
import logging.handlers
import time
import datetime
import pathlib
import shutil
import subprocess
import socket

VERSION = '0.5'

class SnapbackException(Exception): ...

class Snapback(object):
    def __init__(self):
        self.snapshot_root_dir = "/backup/"
        self.logger = None

    def initialise(self, src_node: str, src_dir: str):
        # Work out which node we are running on.
        self.node = socket.gethostname()
        if (src_node == "localhost"):
            self.src_node = self.node
        else:
            self.src_node = src_node

        self.src_dir = src_dir

        src_dir_hash = self.src_dir.replace("/", "#")
        backup_name = self.src_node + ":" + src_dir_hash
        backup_name = backup_name.removesuffix("#")

        # Check that the snapshot root directory exists.
        snapshot_path = pathlib.Path(self.snapshot_root_dir)
        if (snapshot_path.exists()):
            if (not snapshot_path.is_dir()):
                print(f"Snapshot path {snapshot_path} is not a directory. Aborting.")
                raise SnapbackException
        else:
            print(f"Snapshot path {snapshot_path} does not exist. Aborting.")
            raise SnapbackException

        # Create a logger and connect to a file
        self.logger = logging.getLogger(__name__)
        self.logger.setLevel(logging.INFO)

        # Add the log message handler to the logger
        handler = logging.handlers.RotatingFileHandler(f"{self.snapshot_root_dir}snapback.log", \
                                                        maxBytes=20000, backupCount=5)
        formatter = logging.Formatter(fmt='%(asctime)s %(levelname)s:%(message)s', datefmt='%Y-%m-%d %H:%M:%S')
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)

        self.logger.info(f'*** Snapback version {VERSION} running on {self.node} ***')
        self.logger.info(f'Backup of {self.src_dir} from {self.src_node}')
        
        # Check to see if we can talk to the src_node.
        if (not self.src_host_alive()):
            raise SnapbackException

        # Create the backup directory
        self.backup_dir = self.snapshot_root_dir + backup_name + "/"
        try:
            backup_path = pathlib.Path(self.backup_dir).mkdir(exist_ok=True)
        except FileExistsError:
            self.logger.error(f"Directory for backup {self.backup_dir} already exists and is a file (not a directory).")
            raise SnapbackException

        # Check to see if a prior backup failed to complete. Tidy up if required.
        temp_snapshot_path = pathlib.Path(self.backup_dir + "in_progress")
        if (temp_snapshot_path.exists()):
            shutil.rmtree(temp_snapshot_path)
        
    def src_host_alive(self)->bool:
        try:
            if (self.node != self.src_node):
                result = subprocess.run("ping -q -c 1 " + self.src_node, shell=True, stdout=subprocess.DEVNULL)
            return True
        except subprocess.SubprocessError as e:
            self.logger.error(f"Could not communicate with {self.src_node}. {e}")
        return False
    
    def do_backup(self, filter: str):
        # See if we have a filter list specified
        if (filter == ""):
            filter_arg = ""
        else:
            filter_arg = "--exclude-from=" + filter

        if (self.src_node == self.node):
            snapshot_src = self.src_dir
        else:
            snapshot_src = self.src_node + ":" + self.src_dir

        # Construct the destination directory names
        latest_link = self.backup_dir + "latest"
        now = time.localtime()
        self.current_time_str = time.strftime(f"%Y-%m-%dT%H-%M-%S", now)
        self.current_date = datetime.date.today()
        snapshot_dest = self.backup_dir + self.current_time_str
        temp_snapshot_dest = self.backup_dir + "in_progress"

        # Prepare the rsync command and execute
        rsync_cmd = f"/usr/bin/rsync -ahq {filter_arg} --link-dest={latest_link}/ {snapshot_src} {temp_snapshot_dest}" 
        try:
            self.logger.info(f"Starting backup {rsync_cmd}")
            result = subprocess.run(rsync_cmd, shell=True, check=True)
            self.logger.info("Backup written")

            # Remove symlink to previous snapshot and create new symlink to latest snapshot for the next backup to hardlink
            try:
                result = subprocess.run(f"mv {temp_snapshot_dest} {snapshot_dest}; rm -f {latest_link}; ln -s {snapshot_dest} {latest_link}", \
                                        shell=True, check=True)
                    
            except subprocess.SubprocessError as e:
                self.logger.error(f"Error tidying up after snapshot. {e}")

        except subprocess.SubprocessError as e:
            self.logger.error(f"Failure executing {rsync_cmd}. {e}")

    def prune(self):
        self.logger.info("Pruning the backups")

        # Keep all backups from the most recent thirty day period.
        thirty_days = datetime.timedelta(days=30)

        # Make a list of all the backups that could possibly be pruned.
        prune_candidates = []
        backup_path = pathlib.Path(self.backup_dir)
        backup_list = [str(dir_name) for dir_name in backup_path.iterdir()]
        backup_list.sort()
        for dir_name in backup_list:
            parts = dir_name.split("/")
            backup_name = parts[-1]
            if (backup_name != "latest" and backup_name != self.current_time_str):
                date_str = backup_name.partition("T")
                month_str = date_str[0].rpartition("-")
                backup_date = datetime.date.fromisoformat(date_str[0])

                if ((self.current_date - backup_date) > thirty_days):
                    prune_candidates.append((month_str[0],backup_name))    

        # Make sure we keep the earliest backup from each month in the prune candidates list 
        monthly_backups = {}
        prune_list = []
        if (len(prune_candidates) > 1):
            for (month_str, backup_name) in prune_candidates:
                if (month_str in monthly_backups):
                    prune_list.append(backup_name)
                    path_to_prune = pathlib.Path(self.backup_dir, backup_name)
                    self.logger.info(f"Pruning backup {backup_name}.")
                    # shutil.rmtree(path_to_prune)
                else:
                    monthly_backups[month_str] = True


def main():

# Parse the command line 
    import argparse

    parser = argparse.ArgumentParser(prog="Snapback", description="Backup tool utilising rsync")
    parser.add_argument("--node", type=str, help="source node", default="localhost")
    parser.add_argument("--src_dir", type=str, help="source directory to backup", default="/home")
    parser.add_argument("--filter", type=str, help="filter file to apply", default="")
    args = parser.parse_args()

# Now start the backup
    snapback = Snapback()
    snapback.initialise(args.node, args.src_dir)    
    snapback.do_backup(args.filter)
    snapback.prune()

if __name__ == '__main__':
    main()
