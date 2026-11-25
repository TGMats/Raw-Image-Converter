import os
import sys
import time
import shutil
import subprocess
from pathlib import Path

def wait_for_application(process_id):

    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    open_process = kernel32.OpenProcess
    open_process.argtypes = [
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_ulong
    ]
    open_process.restype = ctypes.c_void_p

    get_exit_code = kernel32.GetExitCodeProcess
    get_exit_code.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_ulong)
    ]
    get_exit_code.restype = ctypes.c_int

    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [ctypes.c_void_p]

    print("Waiting for the application to close...")

    while True:

        process_handle = open_process(
            PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            process_id
        )

        if not process_handle:
            break

        exit_code = ctypes.c_ulong()

        result = get_exit_code(
            process_handle,
            ctypes.byref(exit_code)
        )

        close_handle(process_handle)

        if not result or exit_code.value != STILL_ACTIVE:
            break

        time.sleep(1)

    print("Application closed.")
    

def install_update(update_folder, application_folder):

    backup_folder = application_folder.parent / (
        application_folder.name + "_backup"
    )

    staging_folder = application_folder.parent / (
        application_folder.name + "_new"
    )

    print("Creating application backup...")

    if backup_folder.exists():
        shutil.rmtree(backup_folder)

    shutil.copytree(
        application_folder,
        backup_folder
    )

    print("Backup created.")

    try:

        print("Preparing new application...")

        if staging_folder.exists():
            shutil.rmtree(staging_folder)

        shutil.copytree(
            update_folder,
            staging_folder
        )

        print("New application prepared.")

        print("Replacing application folder...")

        shutil.rmtree(application_folder)

        staging_folder.rename(application_folder)

        print("Update installed successfully.")

    except Exception:

        print("Installation failed. Restoring backup...")

        if application_folder.exists():
            shutil.rmtree(application_folder)

        if staging_folder.exists():
            shutil.rmtree(staging_folder)

        shutil.copytree(
            backup_folder,
            application_folder
        )

        print("Backup restored.")

        raise

def launch_application(application_folder):

    application_exe = application_folder / "Raw Image Converter.exe"

    print("Launching updated application...")

    subprocess.Popen(
        [str(application_exe)],
        cwd=str(application_folder)
    )

    print("Updated application launched.")


def main():

    # Read the arguments sent by the main application.
    if len(sys.argv) != 4:
        print("Invalid updater arguments.")
        return

    process_id = int(sys.argv[1])
    update_folder = Path(sys.argv[2])
    application_folder = Path(sys.argv[3])

    print("Updater started.")
    print(f"Main application process: {process_id}")
    print(f"Prepared update: {update_folder}")
    print(f"Application location: {application_folder}")

    # Check that the required folders exist.
    if not update_folder.is_dir():
        print("Update folder does not exist.")
        return

    if not application_folder.is_dir():
        print("Application folder does not exist.")
        return

    wait_for_application(process_id)

    install_update(update_folder, application_folder)

    launch_application(application_folder)


if __name__ == "__main__":
    main()
