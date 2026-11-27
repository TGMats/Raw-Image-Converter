
import threading
import queue
import os
import sys
import json
import rawpy
import shutil
import urllib.request
import tempfile
import zipfile
import subprocess


from pathlib import Path
from converter import convert_raw
from PIL import Image, ImageTk
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from tkinterdnd2 import DND_FILES, TkinterDnD

# --------------------------------------------------
# Tcl / Tk configuration
# --------------------------------------------------

python_dir = Path(sys.base_prefix)

tcl_path = python_dir / "tcl" / "tcl8.6"
tk_path = python_dir / "tcl" / "tk8.6"

if tcl_path.exists():
    os.environ["TCL_LIBRARY"] = str(tcl_path)

if tk_path.exists():
    os.environ["TK_LIBRARY"] = str(tk_path)


# --------------------------------------------------
# Imports
# --------------------------------------------------

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

# --------------------------------------------------
# Application version
# --------------------------------------------------

APP_VERSION = "1.0.0"
GITHUB_OWNER = "TGMats"
GITHUB_REPO = "Raw-Image-Converter"

# --------------------------------------------------
# GitHub update checking
# --------------------------------------------------


def get_latest_release():
    """Retrieve the latest GitHub release and its Windows ZIP asset."""

    url = (
        f"https://api.github.com/repos/"
        f"{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
    )

    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Raw-Image-Converter"
        }
    )

    with urllib.request.urlopen(request, timeout=10) as response:
        release = json.loads(response.read().decode("utf-8"))

    latest_version = release["tag_name"].lstrip("v")

    current_parts = tuple(
        int(part) for part in APP_VERSION.lstrip("v").split(".")
    )

    latest_parts = tuple(
        int(part) for part in latest_version.split(".")
    )

    if latest_parts <= current_parts:
        return None

    # Find the Windows ZIP attached to the release.
    windows_zip = next(
        (
            asset for asset in release.get("assets", [])
            if "windows" in asset["name"].lower()
            and asset["name"].lower().endswith(".zip")
        ),
        None
    )

    if windows_zip is None:
        raise ValueError(
            "The latest GitHub release does not contain a Windows ZIP file."
        )

    return {
        "version": latest_version,
        "url": release["html_url"],
        "notes": release.get("body", ""),
        "asset_name": windows_zip["name"],
        "download_url": windows_zip["browser_download_url"],
        "size": windows_zip["size"]
    }


# --------------------------------------------------
# Application settings
# --------------------------------------------------

# Store application data in the user's Windows AppData folder.
APP_DATA_DIR = (
    Path(os.environ.get(
        "LOCALAPPDATA",
        Path.home() / "AppData" / "Local"
    ))
    / "Raw Image Converter"
)

APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

SETTINGS_FILE = APP_DATA_DIR / "settings.json"
HISTORY_FILE = APP_DATA_DIR / "history.json"

# Locate previous application data for migration.
LEGACY_DATA_DIRS = [Path(__file__).parent]

if getattr(sys, "frozen", False):
    LEGACY_DATA_DIRS.append(Path(sys.executable).parent)

# Migrate existing files without overwriting newer AppData files.
for filename in ("settings.json", "history.json"):

    destination = APP_DATA_DIR / filename

    if not destination.exists():

        for legacy_dir in LEGACY_DATA_DIRS:

            old_file = legacy_dir / filename

            if old_file.is_file():
                shutil.copy2(old_file, destination)
                break

SUPPORTED_RAW_FORMATS = {
    ".cr3",  # Canon
    ".raf",  # Fujifilm
    ".arw"   # Sony
}


def load_settings():
    """Load saved application settings."""

    default_settings = {
    "output_folder": "",
    "output_format": "JPG",
    "jpeg_quality": 95,
    "png_compression": 1,
    "max_workers": 5
    }

    if not SETTINGS_FILE.exists():
        return default_settings

    try:
        with open(SETTINGS_FILE, "r") as file:
            saved_settings = json.load(file)

        default_settings.update(saved_settings)

    except (json.JSONDecodeError, OSError):
        pass

    return default_settings


def save_settings(settings):
    """Save application settings to JSON."""

    with open(SETTINGS_FILE, "w") as file:
        json.dump(settings, file, indent=4)

def load_history():
    """Load previous conversion history."""

    if not HISTORY_FILE.exists():
        return []

    try:
        with open(HISTORY_FILE, "r") as file:
            return json.load(file)

    except (json.JSONDecodeError, OSError):
        return []


def save_history(history):
    """Save conversion history to JSON."""

    with open(HISTORY_FILE, "w") as file:
        json.dump(history, file, indent=4)
        
# --------------------------------------------------
# Main application
# --------------------------------------------------

def main():

    root = TkinterDnD.Tk()
    downloaded_update_path = None
    prepared_update_path = None
    root.title("RAW Image Converter")

    # Allow the window to resize
    root.resizable(True, True)

    # Minimum window dimensions
    root.minsize(800, 600)

    # Start maximised
    #root.state("zoomed")
    
    # Application data
    settings = load_settings()
    history = load_history()
    selected_files = set()
    file_status = {}
    
    # Background conversion controls
    conversion_queue = queue.Queue()
    cancel_event = threading.Event()
    conversion_running = False
    conversion_start_time = None
    admin_unlocked = False

    output_folder = tk.StringVar(
        value=settings["output_folder"]
    )

    output_format = tk.StringVar(
        value=settings["output_format"]
    )

    jpeg_quality = tk.IntVar(
        value=settings["jpeg_quality"]
    )
    
    png_compression = tk.IntVar(
        value=settings["png_compression"]
    )

    max_workers = tk.IntVar(
        value=settings["max_workers"]
    )
    
    filename_prefix = tk.StringVar()
    
    # --------------------------------------------------
    # Main layout
    # --------------------------------------------------

    title = ttk.Label(
        root,
        text="RAW Image Converter",
        font=("Segoe UI", 22, "bold")
    )
    title.pack(pady=(20, 5))

    subtitle = ttk.Label(
        root,
        text="Convert RAW images to JPG or PNG locally"
    )
    subtitle.pack(pady=(0, 20))
    
    # Bottom application bar
    bottom_bar = ttk.Frame(root)
    bottom_bar.pack(
        side=tk.BOTTOM,
        fill=tk.X,
        padx=20,
        pady=(0, 8)
    )

    footer = ttk.Label(
        bottom_bar,
        text="Supports multiple camera RAW formats. | Made by Tomás Matias © 2026",
        font=("Segoe UI", 8),
        foreground="gray"
    )
    footer.pack(side=tk.LEFT)

    # Create tabs
    notebook = ttk.Notebook(root)
    notebook.pack(
        fill=tk.BOTH,
        expand=True,
        padx=20,
        pady=(0, 20)
    )

    converter_tab = ttk.Frame(notebook, padding=15)
    settings_tab = ttk.Frame(notebook, padding=15)
    history_tab = ttk.Frame(notebook, padding=15)
    admin_tab = ttk.Frame(notebook, padding=15)

    notebook.add(converter_tab, text="Converter")
    notebook.add(settings_tab, text="Settings")
    notebook.add(history_tab, text="History")
    
    
    def unlock_admin():

        nonlocal admin_unlocked

        passcode = simpledialog.askstring(
            "Admin Access",
            "Enter admin passcode:",
            show="*"
        )

        if passcode is None:
            return

        if passcode == "0807":

            admin_unlocked = True

            if str(admin_tab) not in notebook.tabs():
                notebook.add(admin_tab, text="Admin")

            notebook.select(admin_tab)

            admin_access_button.config(
                text="Hide Admin Settings",
                command=hide_admin
            )

            messagebox.showinfo(
                "Access granted",
                "Admin settings unlocked."
            )

        else:
            messagebox.showerror(
                "Access denied",
                "Incorrect passcode."
            )


    def hide_admin():

        nonlocal admin_unlocked

        notebook.forget(admin_tab)

        admin_unlocked = False

        admin_access_button.config(
            text="Unlock Admin Settings",
            command=unlock_admin
        )

    
    
    def show_update_result(
        release,
        about_window,
        update_button,
        download_status_label,
        download_progress
    ):

        if not about_window.winfo_exists():
            return

        update_button.config(
            state="normal",
            text="Check for Updates"
        )

        if release is None:

            messagebox.showinfo(
                "No Updates Available",
                f"You are running the latest version ({APP_VERSION}).",
                parent=about_window
            )

        else:

            update_available = messagebox.askyesno(
                "Update Available",
                f"A newer version is available!\n\n"
                f"Current version: {APP_VERSION}\n"
                f"Latest version: {release['version']}\n\n"
                f"Would you like to download it now?",
                parent=about_window
            )

            if update_available:

                download_status_label.config(
                    text="Preparing download..."
                )

                download_progress["value"] = 0

                update_button.config(
                    state="disabled",
                    text="Downloading..."
                )

                download_update(
                    release,
                    about_window,
                    update_button,
                    download_status_label,
                    download_progress
                )


    def update_download_progress(
        percent,
        about_window,
        download_status_label,
        download_progress
    ):

        if not about_window.winfo_exists():
            return

        download_progress["value"] = percent

        download_status_label.config(
            text=f"Downloading update... {percent}%"
        )


    
    def show_download_complete(
        file_path,
        about_window,
        update_button,
        download_status_label
    ):

        if not about_window.winfo_exists():
            return

        download_status_label.config(
            text="Preparing installation..."
        )

        update_button.config(
            state="disabled",
            text="Preparing..."
        )

        threading.Thread(
            target=prepare_update,
            args=(
                file_path,
                about_window,
                update_button,
                download_status_label
            ),
            daemon=True
        ).start()
        
    
    def install_prepared_update():

        if not prepared_update_path:
            messagebox.showerror(
                "Update Error",
                "No prepared update was found.",
                parent=root
            )
            return

        # Prevent updates while conversions are running.
        if conversion_running:
            messagebox.showwarning(
                "Conversion in Progress",
                "Please wait until all conversions have finished before installing an update.",
                parent=root
            )
            return

        # Only allow installation from the packaged application.
        if not getattr(sys, "frozen", False):
            messagebox.showwarning(
                "Development Mode",
                "Updates can only be installed from the packaged application.",
                parent=root
            )
            return

        # Locate the installed application.
        application_folder = Path(sys.executable).resolve().parent

        # Locate the updater inside the prepared download.
        updater_source = (
            Path(prepared_update_path)
            / "Raw Image Converter Updater.exe"
        )

        if not updater_source.is_file():
            messagebox.showerror(
                "Updater Missing",
                "The updater executable could not be found.",
                parent=root
            )
            return

        try:

            # Create a temporary folder outside the application.
            updater_folder = Path(tempfile.mkdtemp(
                prefix="raw_image_converter_updater_"
            ))

            updater_exe = updater_folder / updater_source.name

            # Copy the updater so it won't be locked during installation.
            shutil.copy2(
                updater_source,
                updater_exe
            )

            # Start the updater and tell it which application to update.
            subprocess.Popen(
                [
                    str(updater_exe),
                    str(os.getpid()),
                    str(prepared_update_path),
                    str(application_folder)
                ],
                cwd=str(updater_folder)
            )

            # Close the current application.
            root.destroy()

        except Exception as error:

            messagebox.showerror(
                "Installation Error",
                f"Could not start the updater:\n\n{error}",
                parent=root
            )

            
    def show_preparation_complete(
        extract_path,
        about_window,
        update_button,
        download_status_label
        ):

            nonlocal prepared_update_path

            prepared_update_path = extract_path

            if not about_window.winfo_exists():
                return

            update_button.config(
                state="normal",
                text="Check for Updates"
            )

            download_status_label.config(
                text="Update ready to install!"
            )
            
            install_button = ttk.Button(
                about_window.bottom_button_frame,
                text="Install Update",
                command=install_prepared_update
            )

            install_button.pack(side=tk.LEFT, padx=5)

            messagebox.showinfo(
                "Update Prepared",
                "The update has been downloaded, extracted and validated.\n\n"
                "Your current application has not been changed.",
                parent=about_window
            )


    def show_preparation_error(
        error,
        about_window,
        update_button,
        download_status_label
    ):

        if not about_window.winfo_exists():
            return

        update_button.config(
            state="normal",
            text="Check for Updates"
        )

        download_status_label.config(
            text="Could not prepare update."
        )

        messagebox.showerror(
            "Update Preparation Failed",
            f"The downloaded update could not be prepared.\n\n{error}",
            parent=about_window
        )


    def prepare_update(
        file_path,
        about_window,
        update_button,
        download_status_label
    ):

        extract_path = None

        try:

            # Create a separate temporary extraction folder.
            extract_path = tempfile.mkdtemp(
                prefix="raw_image_converter_update_"
            )

            with zipfile.ZipFile(file_path, "r") as archive:

                # Check that the ZIP file is not corrupted.
                corrupted_file = archive.testzip()

                if corrupted_file is not None:
                    raise ValueError(
                        f"The ZIP contains a corrupted file: {corrupted_file}"
                    )

                # Check archive paths before extracting.
                for member in archive.namelist():

                    member_path = Path(member)

                    if (
                        member_path.is_absolute()
                        or ".." in member_path.parts
                        or (
                            member_path.parts
                            and ":" in member_path.parts[0]
                        )
                        ):
                        raise ValueError(
                            "The ZIP contains an unsafe file path."
                        )

                # Extract the archive.
                archive.extractall(extract_path)

            extracted_folder = Path(extract_path)

            # Check that the expected application files exist.
            application_exe = (
                extracted_folder / "Raw Image Converter.exe"
            )

            internal_folder = extracted_folder / "_internal"
            
            updater_exe = (
                extracted_folder / "Raw Image Converter Updater.exe"
            )
            
            if not updater_exe.is_file():
                raise FileNotFoundError(
                    "Raw Image Converter Updater.exe was not found in the ZIP."
                )

            if not application_exe.is_file():
                raise FileNotFoundError(
                    "Raw Image Converter.exe was not found in the ZIP."
                )

            if not internal_folder.is_dir():
                raise FileNotFoundError(
                    "The required _internal folder was not found in the ZIP."
                )

            # Tell the main application that preparation succeeded.
            root.after(
                0,
                lambda path=extract_path:
                show_preparation_complete(
                    path,
                    about_window,
                    update_button,
                    download_status_label
                )
            )

        except Exception as error:

            # Remove incomplete extraction files.
            if extract_path and os.path.exists(extract_path):
                shutil.rmtree(extract_path, ignore_errors=True)

            root.after(
                0,
                lambda error=error:
                show_preparation_error(
                    error,
                    about_window,
                    update_button,
                    download_status_label
                )
            )


    def download_update(
        release,
        about_window,
        update_button,
        download_status_label,
        download_progress
    ):

        def worker():

            temp_path = None

            try:

                request = urllib.request.Request(
                    release["download_url"],
                    headers={
                        "User-Agent": "Raw-Image-Converter"
                    }
                )

                with urllib.request.urlopen(
                    request,
                    timeout=30
                ) as response:

                    expected_size = int(
                        release.get("size")
                        or response.headers.get("Content-Length")
                        or 0
                    )

                    file_descriptor, temp_path = tempfile.mkstemp(
                        prefix="raw_image_converter_update_",
                        suffix=".zip"
                    )

                    os.close(file_descriptor)

                    downloaded_size = 0

                    with open(temp_path, "wb") as update_file:

                        while True:

                            chunk = response.read(64 * 1024)

                            if not chunk:
                                break

                            update_file.write(chunk)

                            downloaded_size += len(chunk)

                            if expected_size > 0:

                                percent = min(
                                    int(
                                        downloaded_size
                                        / expected_size * 100
                                    ),
                                    100
                                )

                                root.after(
                                    0,
                                    lambda percent=percent:
                                    update_download_progress(
                                        percent,
                                        about_window,
                                        download_status_label,
                                        download_progress
                                    )
                                )

                if (
                    expected_size > 0
                    and downloaded_size != expected_size
                ):
                    raise ValueError(
                        "The downloaded file size does not match "
                        "the expected release size."
                    )

                root.after(
                    0,
                    lambda file_path=temp_path:
                    show_download_complete(
                        file_path,
                        about_window,
                        update_button,
                        download_status_label
                    )
                )

            except Exception as error:

                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)

                root.after(
                    0,
                    lambda error=error: show_update_error(
                        error,
                        about_window,
                        update_button,
                        download_status_label,
                        download_progress
                    )
                )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    def show_update_error(error, about_window, update_button, download_status_label, download_progress):

        if not about_window.winfo_exists():
            return

        update_button.config(
            state="normal",
            text="Check for Updates"
        )

        messagebox.showerror(
            "Update Check Failed",
            f"Could not check for updates.\n\n{error}",
            parent=about_window
        )


    def check_for_updates(about_window, update_button, download_status_label, download_progress):

        update_button.config(
            state="disabled",
            text="Checking..."
        )

        def worker():

            try:
                release = get_latest_release()

                root.after(
                    0,
                    lambda: show_update_result(
                        release,
                        about_window,
                        update_button,
                        download_status_label,
                        download_progress
                    )
                )

            except Exception as error:

                root.after(
                    0,
                    lambda error=error: show_update_error(
                        error,
                        about_window,
                        update_button,
                        download_status_label,
                        download_progress  
                    )
                )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()


    def show_about():

        about_window = tk.Toplevel(root)
        about_window.title("About RAW Image Converter")
        about_window.geometry("380x400")
        about_window.resizable(False, False)
        about_window.transient(root)

        about_title = ttk.Label(
            about_window,
            text="RAW Image Converter",
            font=("Segoe UI", 20, "bold")
        )
        about_title.pack(pady=(25, 5))

        version_label = ttk.Label(
            about_window,
            text=f"Version {APP_VERSION}",
            font=("Segoe UI", 9)
        )
        version_label.pack(pady=5)

        description_label = ttk.Label(
            about_window,
            text="A desktop application for batch converting\ncamera RAW images into high-quality JPG or PNG files.",
            justify=tk.CENTER
        )
        description_label.pack(pady=15)

        developer_label = ttk.Label(
            about_window,
            text="Made by Tomás Matias © 2026",
            font=("Segoe UI", 9, "bold")
        )
        developer_label.pack(pady=5)
        
        github_label = ttk.Label(
            about_window,
            text=f"GitHub: {GITHUB_OWNER}/{GITHUB_REPO}",
            foreground="blue",
            cursor="hand2"
        )
        github_label.pack(pady=5)

        github_label.bind(
            "<Button-1>",
            lambda event: __import__("webbrowser").open(
                f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
            )
        )
        
        update_button = ttk.Button(
            about_window,
            text="Check for Updates",
            command=lambda: check_for_updates(
                about_window,
                update_button,
                download_status_label,
                download_progress
            )
        )
        update_button.pack(pady=(15, 0))
        
        # Update download progress
        download_status_label = ttk.Label(
            about_window,
            text="",
            font=("Segoe UI", 8)
        )
        download_status_label.pack(pady=(10, 2))

        download_progress = ttk.Progressbar(
            about_window,
            orient="horizontal",
            mode="determinate",
            length=250,
            maximum=100
        )
        download_progress.pack(pady=2)
        
        # Bottom button area
        bottom_button_frame = ttk.Frame(about_window)
        bottom_button_frame.pack(side=tk.BOTTOM, pady=15)
        about_window.bottom_button_frame = bottom_button_frame
        

        close_button = ttk.Button(
            bottom_button_frame,
            text="Close",
            command=about_window.destroy
        )
        close_button.pack(side=tk.LEFT, padx=5)

    # --------------------------------------------------
    # Converter tab functions
    # --------------------------------------------------
    
    
    preview_original_image = None
    zoom_enabled = tk.BooleanVar(value=True)

    def render_preview_image(image_to_render=None):
        """Resize the preview image to fit the available space."""

        if image_to_render is None:
            image_to_render = preview_original_image

        if image_to_render is None:
            return

        preview_width = preview_label.winfo_width()
        preview_height = preview_label.winfo_height()

        if preview_width <= 1 or preview_height <= 1:
            return

        image = image_to_render.copy()

        image.thumbnail(
            (preview_width - 10, preview_height - 10),
            Image.Resampling.LANCZOS
        )

        photo = ImageTk.PhotoImage(image)

        preview_label.config(image=photo, text="")
        preview_label.image = photo

    def show_image_preview(event=None):
        """Display a thumbnail of the selected RAW image."""

        nonlocal preview_original_image

        selected_indices = file_list.curselection()

        if not selected_indices:
            preview_original_image = None
            preview_label.config(
                image="",
                text="Select a photo to preview"
            )
            preview_label.image = None
            return

        sorted_files = sorted(
            selected_files,
            key=lambda path: (path.name.lower(), str(path).lower())
        )

        selected_path = sorted_files[selected_indices[0]]

        try:
            with rawpy.imread(str(selected_path)) as raw:
                rgb_image = raw.postprocess(
                    use_camera_wb=True,
                    output_bps=8,
                    half_size=True,
                    demosaic_algorithm=rawpy.DemosaicAlgorithm.PPG
                )

            preview_original_image = Image.fromarray(rgb_image)

            render_preview_image()

        except Exception as error:
            preview_original_image = None
            preview_label.config(
                image="",
                text=f"Could not preview image:\n{error}"
            )
            preview_label.image = None


    def zoom_image_preview(event):
        """Zoom into the image around the mouse pointer."""

        if not zoom_enabled.get() or preview_original_image is None:
            return

        original_width, original_height = preview_original_image.size

        preview_width = preview_label.winfo_width()
        preview_height = preview_label.winfo_height()

        if preview_width <= 0 or preview_height <= 0:
            return

        zoom_factor = 2

        crop_width = int(original_width / zoom_factor)
        crop_height = int(original_height / zoom_factor)

        center_x = int(event.x / preview_width * original_width)
        center_y = int(event.y / preview_height * original_height)

        left = max(0, min(
            center_x - crop_width // 2,
            original_width - crop_width
        ))

        top = max(0, min(
            center_y - crop_height // 2,
            original_height - crop_height
        ))

        cropped_image = preview_original_image.crop((
            left,
            top,
            left + crop_width,
            top + crop_height
        ))

        render_preview_image(cropped_image)

    
    def refresh_file_list():

        # Remember the current scroll position.
        scroll_position = file_list.yview()[0]

        # Use the current list order to remember selected files.
        old_sorted_files = sorted(
            selected_files,
            key=lambda path: (path.name.lower(), str(path).lower())
        )

        selected_indices = file_list.curselection()

        previously_selected = {
            old_sorted_files[index]
            for index in selected_indices
            if index < len(old_sorted_files)
        }

        # Clear the existing list.
        file_list.delete(0, tk.END)

        # Sort files consistently.
        sorted_files = sorted(
            selected_files,
            key=lambda path: (path.name.lower(), str(path).lower())
        )

        # Rebuild the list with updated statuses.
        for file_path in sorted_files:

            status = file_status.get(file_path, "Waiting")

            if status == "Converted":
                display_text = f"✓  {file_path.name}"

            elif status == "Failed":
                display_text = f"✕  {file_path.name}"

            elif status == "Converting":
                display_text = f"⏳  {file_path.name}"

            else:
                display_text = f"○  {file_path.name}"

            file_list.insert(tk.END, display_text)

            index = file_list.size() - 1

            if status == "Converted":
                file_list.itemconfig(index, fg="green")

            elif status == "Failed":
                file_list.itemconfig(index, fg="red")

        # Restore the previously selected files.
        for index, file_path in enumerate(sorted_files):

            if file_path in previously_selected:
                file_list.selection_set(index)

        # Restore the scroll position.
        file_list.yview_moveto(scroll_position)

        file_count_label.config(
            text=f"{len(selected_files)} photos selected"
        )
        
        update_conversion_summary()

    def update_conversion_summary():

        completed = sum(
            1 for file_path in selected_files
            if file_status.get(file_path) == "Converted"
        )

        failed = sum(
            1 for file_path in selected_files
            if file_status.get(file_path) == "Failed"
        )

        remaining = len(selected_files) - completed - failed

        conversion_summary_label.config(
            text=(
                f"Completed: {completed}  |  "
                f"Failed: {failed}  |  "
                f"Remaining: {remaining}"
            )
        )
        
    def add_files():

        files = filedialog.askopenfilenames(
            title="Select RAW photos",
            filetypes=[
                (
                    "Supported RAW files",
                    "*.CR3 *.cr3 *.RAF *.raf *.ARW *.arw"
                ),
                ("All files", "*.*")
            ]
        )

        for file in files:

            file_path = Path(file)

            if file_path.suffix.lower() in SUPPORTED_RAW_FORMATS:
                selected_files.add(file_path)

                # Give newly added files their default status.
                file_status[file_path] = "Waiting"

        refresh_file_list()
        
        
    def add_dropped_items(event):

            dropped_items = root.tk.splitlist(event.data)

            added_files = set()

            for item in dropped_items:

                path = Path(item)

                if path.is_file() and path.suffix.lower() in SUPPORTED_RAW_FORMATS:
                    added_files.add(path)

                elif path.is_dir():

                    for file in path.rglob("*"):

                        if file.is_file() and file.suffix.lower() in SUPPORTED_RAW_FORMATS:
                            added_files.add(file)

            new_files = added_files - selected_files

            selected_files.update(new_files)

            for file_path in new_files:
                file_status[file_path] = "Waiting"

            if new_files:
                refresh_file_list()

            else:
                messagebox.showinfo(
                    "No new photos found",
                    "No new photos were found in the dropped items."
                )
        
    def add_folder():

        folder = filedialog.askdirectory(
            title="Select folder containing the images you want to convert"
        )

        if not folder:
            return

        folder_path = Path(folder)

        raw_files = [
            file for file in folder_path.rglob("*")
            if file.is_file()
            and file.suffix.lower() in SUPPORTED_RAW_FORMATS
        ]

        if not raw_files:
            messagebox.showinfo(
                "No photos found",
                "This folder does not contain any supported photos."
            )
            return

        selected_files.update(raw_files)
        refresh_file_list()

    

    def clear_files():

        nonlocal preview_original_image
        
        if not selected_files:
            return

        confirm = messagebox.askyesno(
        "Clear All Photos",
        "Are you sure you want to remove ALL selected photos?"
        )

        if not confirm:
            return

        selected_files.clear()
        file_status.clear()

        
        preview_original_image = None

        refresh_file_list()

        preview_label.config(
            image="",
            text="Select a photo to preview"
        )
        preview_label.image = None
        
    def remove_selected_files():
        
        nonlocal preview_original_image

        selected_indices = file_list.curselection()

        if not selected_indices:
            messagebox.showinfo(
                "No photos selected",
               "Please select one or more photos to remove."
            )
            return

        sorted_files = sorted(
            selected_files,
            key=lambda path: (path.name.lower(), str(path).lower())
        )

        files_to_remove = [
            sorted_files[index]
            for index in selected_indices
        ]

        for file_path in files_to_remove:
            selected_files.remove(file_path)
            file_status.pop(file_path, None)

        
        preview_original_image = None

        refresh_file_list()

        preview_label.config(
            image="",
            text="Select a photo to preview"
        )
        preview_label.image = None

    
    
    def start_conversion():
        nonlocal conversion_running, conversion_start_time
        
        files_to_convert = [
            file_path
            for file_path in selected_files
            if file_status.get(file_path) != "Converted"
        ]

        if not selected_files:
            messagebox.showwarning(
                "No files selected",
                "Please add some supported image files first."
            )
            return

        if not files_to_convert:
            messagebox.showinfo(
                "Nothing to convert",
                "All selected photos have already been converted."
            )
            return
        
        if conversion_running:
            return

        folder = output_folder.get().strip()

        if not folder or not Path(folder).is_dir():
            messagebox.showerror(
                "Invalid destination",
                "Please choose a valid output folder in Settings."
            )
            return

        output_format_value = output_format.get()
        prefix_value = filename_prefix.get().strip()

        # Prevent characters that Windows does not allow in filenames.
        invalid_characters = '<>:"/\\|?*'

        if any(char in invalid_characters or ord(char) < 32 for char in prefix_value):
            messagebox.showerror(
                "Invalid filename prefix",
                'The prefix cannot contain these characters: <>:"/\\|?*'
            )
            return

        try:
            quality_value = jpeg_quality.get()
        except (tk.TclError, ValueError):
            messagebox.showerror(
                "Invalid quality",
                "Please enter a valid JPEG quality."
            )
            return

        if output_format_value == "JPG":
            if not 50 <= quality_value <= 100:
                messagebox.showerror(
                    "Invalid quality",
                    "JPEG quality must be between 50 and 100."
                )
                return

        files_to_convert = sorted(
            files_to_convert,
            key=lambda path: path.name.lower()
        )
        # Reset all selected files to Waiting.
        for file_path in files_to_convert:
            file_status[file_path] = "Waiting"

        refresh_file_list()

        cancel_event.clear()
        conversion_running = True

        conversion_start_time = __import__("time").time()
        
        estimated_time_label.config(
            text="Estimated time remaining: Calculating..."
        )
        
        convert_button.config(state=tk.DISABLED)
        cancel_button.config(state=tk.NORMAL)
        
        add_files_button.config(state=tk.DISABLED)
        add_folder_button.config(state=tk.DISABLED)
        clear_files_button.config(state=tk.DISABLED)
        remove_selected_button.config(state=tk.DISABLED)
        
        files_frame.drop_target_unregister()

        progress_bar["maximum"] = len(files_to_convert)
        progress_bar["value"] = 0

        status_label.config(
            text=f"Starting conversion of {len(files_to_convert)} photos..."
        )

        worker = threading.Thread(
            target=conversion_worker,
            args=(
                files_to_convert,
                folder,
                output_format_value,
                quality_value,
                png_compression.get(),
                prefix_value,
                settings["max_workers"]
            ),
            daemon=True
        )

        worker.start()
        root.after(100, check_conversion_queue)


    
    
    def conversion_worker(
        files,
        folder,
        output_format_value,
        quality_value,
        png_compression_value,
        prefix_value,
        max_workers_value
    ):
        successful = 0
        failures = []
        completed = 0
        completed_files = set()

        file_iterator = iter(files)

        with ThreadPoolExecutor(max_workers=max_workers_value) as executor:

            pending = {}

            # Submit a new conversion, if cancellation hasn't been requested.
            def submit_next():

                if cancel_event.is_set():
                    return False

                try:
                    file_path = next(file_iterator)
                except StopIteration:
                    return False

                future = executor.submit(
                    convert_raw,
                    input_path=file_path,
                    output_folder=folder,
                    output_format=output_format_value,
                    jpeg_quality=quality_value,
                    png_compression=png_compression_value,
                    filename_prefix=prefix_value
                )

                pending[future] = file_path

                conversion_queue.put(("converting", file_path))

                return True

            # Initially submit up to the configured worker limit.
            for _ in range(max_workers_value):
                if not submit_next():
                    break

            # Process completed conversions and refill available worker slots.
            while pending:

                done, _ = wait(
                    pending,
                    return_when=FIRST_COMPLETED
                )

                for future in done:

                    file_path = pending.pop(future)

                    output_path = None
                    error_message = ""

                    try:
                        output_path = future.result()
                        successful += 1
                        success = True

                    except Exception as error:
                        error_message = str(error)
                        failures.append((file_path.name, error_message))
                        success = False
                    
                    completed += 1
                    completed_files.add(file_path)

                    conversion_queue.put((
                        "progress",
                        completed,
                        file_path,
                        success,
                        output_path,
                        error_message
                    ))
                # If cancelled, stop submitting and cancel jobs
                # that haven't started yet.
                if cancel_event.is_set():

                    for future, file_path in list(pending.items()):

                        if future.cancel():
                            pending.pop(future)

                else:

                    # Keep the configured number of worker slots filled.
                    while len(pending) < max_workers_value:

                        if not submit_next():
                            break

        # Return unfinished photos to the Waiting status.
        for file_path in files:

            if file_path not in completed_files:
                conversion_queue.put(("waiting", file_path))

        conversion_queue.put((
            "finished",
            successful,
            failures,
            cancel_event.is_set(),
            folder
        ))



    def check_conversion_queue():
        nonlocal conversion_running, conversion_start_time

        try:
            while True:
                message = conversion_queue.get_nowait()
                
                if message[0] == "converting":

                    _, file_path = message

                    file_status[file_path] = "Converting"
                    refresh_file_list()

                elif message[0] == "waiting":

                    _, file_path = message

                    file_status[file_path] = "Waiting"
                    refresh_file_list()

                elif message[0] == "progress":
                    
                    _, index, file_path, success, output_path, error_message = message

                    # Find the file associated with this result.
                    file_status[file_path] = (
                        "Converted" if success else "Failed"
                    )
                    history_entry = {
                        "date": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "original_file": file_path.name,
                        "output_file": output_path.name if output_path else "",
                        "format": output_format.get(),
                        "status": "Success" if success else "Failed",
                        "error": error_message
                    }

                    history.append(history_entry)

                    try:
                        save_history(history)

                    except OSError as error:
                        print(f"Could not save conversion history: {error}")
                    
                    refresh_history_table()

                    refresh_file_list()

                    progress_bar["value"] = index
                    
                    elapsed_time = __import__("time").time() - conversion_start_time

                    average_time = elapsed_time / index

                    remaining_files = int(progress_bar["maximum"]) - index

                    estimated_remaining = average_time * remaining_files

                    minutes, seconds = divmod(int(estimated_remaining), 60)

                    estimated_time_label.config(
                        text=f"Estimated time remaining: {minutes:02d}:{seconds:02d}"
                    )

                    status = "Converted" if success else "Failed"

                    status_label.config(
                        text=f"{status}: {file_path.name} ({index}/{int(progress_bar['maximum'])})"
                    )

                elif message[0] == "finished":
                    _, successful, failures, cancelled, folder = message

                    conversion_running = False
                    

                    convert_button.config(state=tk.NORMAL)
                    cancel_button.config(state=tk.DISABLED)
                    
                    add_files_button.config(state=tk.NORMAL)
                    add_folder_button.config(state=tk.NORMAL)
                    clear_files_button.config(state=tk.NORMAL)
                    remove_selected_button.config(state=tk.NORMAL)
                    
                    files_frame.drop_target_register(DND_FILES)
                    
                    estimated_time_label.config(
                        text="Estimated time remaining: Complete"
                    )

                    if cancelled:
                        status_label.config(text="Conversion cancelled.")
                    else:
                        status_label.config(text="Conversion completed.")

                    summary = (
                        f"Successful: {successful}\n"
                        f"Failed: {len(failures)}"
                    )

                    if cancelled:
                        summary += "\n\nThe batch was cancelled."

                    if failures:
                        summary += "\n\nFailed files:\n"

                        for filename, error in failures[:10]:
                            summary += f"\n• {filename}: {error}"

                        if len(failures) > 10:
                            summary += (
                                f"\n\nAnd {len(failures) - 10} more failures."
                            )

                    messagebox.showinfo(
                        "Conversion report",
                        summary
                    )
                    if successful > 0:
                        open_output_folder(folder)
                    return

        except queue.Empty:
            pass

        if conversion_running:
            root.after(100, check_conversion_queue)


    def cancel_conversion():
        if conversion_running:
            cancel_event.set()
            cancel_button.config(state=tk.DISABLED)

            status_label.config(
                text="Cancelling current conversions..."
            )


    def open_output_folder(folder=None):

        folder = folder or output_folder.get().strip()

        if not folder:
            messagebox.showwarning(
                "No output folder",
                "Please choose an output folder in Settings first."
            )
            return

        folder_path = Path(folder)

        if not folder_path.is_dir():
            messagebox.showerror(
                "Folder not found",
                "The selected output folder does not exist."
            )
            return

        try:
            if sys.platform == 'win32':
                os.startfile(str(folder_path))
            elif sys.platform == "darwin":
                subprocess.run(["open", str(folder_path)], check=True)

        except (OSError, subprocess.CalledProcessError) as error:
            messagebox.showerror(
                "Could not open folder",
                f"An error occurred:\n{error}"
            )

    # --------------------------------------------------
    # Converter tab interface
    # --------------------------------------------------
    
    button_frame = ttk.Frame(converter_tab)
    button_frame.pack(fill=tk.X, padx=5, pady=(5, 0))

    # Left-side buttons
    left_button_frame = ttk.Frame(button_frame)
    left_button_frame.pack(side=tk.LEFT)

    add_files_button = ttk.Button(
        left_button_frame,
        text="Add Files",
        command=add_files
    )
    add_files_button.pack(side=tk.LEFT, padx=5)

    add_folder_button = ttk.Button(
        left_button_frame,
        text="Add Folder",
        command=add_folder
    )
    add_folder_button.pack(side=tk.LEFT, padx=5)

    clear_files_button = ttk.Button(
        left_button_frame,
        text="Clear Selection",
        command=remove_selected_files
    )
    clear_files_button.pack(side=tk.LEFT, padx=5)


    # Right-side button
    right_button_frame = ttk.Frame(button_frame)
    right_button_frame.pack(side=tk.RIGHT)

    remove_selected_button = ttk.Button(
        right_button_frame,
        text="Clear All",
        command=clear_files
    )
    remove_selected_button.pack(side=tk.RIGHT, padx=5)

    # Bottom controls - reserve space for conversion actions
    bottom_controls = ttk.Frame(converter_tab)
    bottom_controls.pack(
        side=tk.BOTTOM,
        fill = tk.X,
        padx=5,
        pady=(0,5)
    )

    
    # Selected photos section
    files_frame = ttk.LabelFrame(
        converter_tab,
        text="Selected Photos",
        padding=10
    )
    files_frame.pack(
        fill=tk.BOTH,
        expand=True,
        padx=5,
        pady=15
    )
    files_frame.drop_target_register(DND_FILES)
    files_frame.dnd_bind("<<Drop>>", add_dropped_items)

    # Photo list on the left
    list_frame = ttk.Frame(files_frame)
    list_frame.pack(
        side=tk.LEFT,
        fill=tk.BOTH,
        expand=True
    )

    file_list = tk.Listbox(
        list_frame,
        font=("Segoe UI", 10),
        selectmode=tk.EXTENDED
    )
    file_list.pack(
        side=tk.LEFT,
        fill=tk.BOTH,
        expand=True
    )

    scrollbar = ttk.Scrollbar(
        list_frame,
        orient=tk.VERTICAL,
        command=file_list.yview
    )
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    file_list.config(
        yscrollcommand=scrollbar.set
    )
    
    file_list.bind(
        "<<ListboxSelect>>",
        show_image_preview
    )

    # Image preview on the right
    preview_frame = ttk.LabelFrame(
        files_frame,
        text="Image Preview",
        padding=10
    )
    preview_frame.configure(width=260)
    
    preview_frame.pack(
        side=tk.RIGHT,
        fill=tk.BOTH,
        padx=(10, 0)
    )
    
    zoom_toggle = ttk.Checkbutton(
        preview_frame,
        text="Enable hover zoom",
        variable=zoom_enabled,
        command=lambda: show_image_preview() if not zoom_enabled.get() else None
    )

    zoom_toggle.pack(
        anchor=tk.W,
        pady=(0, 5)
    )

    preview_label = ttk.Label(
        preview_frame,
        text="Select a photo to preview",
        anchor=tk.CENTER,
        justify=tk.CENTER
    )
    preview_label.pack(
        fill=tk.BOTH,
        expand=True
    )

    preview_label.bind(
        "<Configure>",
        lambda event:render_preview_image()
    )
    
    preview_label.bind(
        "<Motion>",
        zoom_image_preview
    )
    
    preview_label.bind(
        "<Leave>",
        show_image_preview
    )


    file_count_label = ttk.Label(
        bottom_controls,
        text="0 photos selected"
    )
    file_count_label.pack(pady=5)
    
    conversion_summary_label = ttk.Label(
        bottom_controls,
        text="Completed: 0  |  Failed: 0  |  Remaining: 0",
        font=("Segoe UI", 10)
    )
    conversion_summary_label.pack(pady=5)
    
    # Conversion progress

    progress_bar = ttk.Progressbar(
        bottom_controls,
        orient=tk.HORIZONTAL,
        mode="determinate",
        length=400
    )
    progress_bar.pack(fill=tk.X, padx=5, pady=(15, 5))

    status_label = ttk.Label(
        bottom_controls,
        text="Ready to convert."
    )
    status_label.pack(pady=5)
    
    estimated_time_label = ttk.Label(
        bottom_controls,
        text="Estimated time remaining: --"
    )
    estimated_time_label.pack(pady=5)

    # Filename prefix

    prefix_frame = ttk.Frame(bottom_controls)
    prefix_frame.pack(fill=tk.X, padx=5, pady=(10, 0))

    prefix_label = ttk.Label(
        prefix_frame,
        text="Filename prefix (optional):"
    )
    prefix_label.pack(side=tk.LEFT, padx=(0, 10))

    prefix_entry = ttk.Entry(
        prefix_frame,
        textvariable=filename_prefix,
        width=20
    )
    prefix_entry.pack(side=tk.LEFT)


    # Conversion buttons

    conversion_button_frame = ttk.Frame(bottom_controls)
    conversion_button_frame.pack(fill=tk.X, padx=5, pady=15)
    
    open_folder_button = ttk.Button(
        conversion_button_frame,
        text="Open Output Folder",
        command=open_output_folder
    )
    open_folder_button.pack(side=tk.LEFT, padx=5)

    cancel_button = ttk.Button(
        conversion_button_frame,
        text="Cancel",
        command=cancel_conversion,
        state=tk.DISABLED
    )
    cancel_button.pack(side=tk.RIGHT, padx=5)
    
    convert_button = ttk.Button(
            conversion_button_frame,
            text="Convert Images",
            command=start_conversion
        )
    convert_button.pack(side=tk.RIGHT, padx=5)
    
    # --------------------------------------------------
    # History tab interface
    # --------------------------------------------------

    history_title = ttk.Label(
        history_tab,
        text="Conversion History",
        font=("Segoe UI", 14, "bold")
    )
    history_title.pack(anchor=tk.W, pady=(10, 15))

    history_frame = ttk.Frame(history_tab)
    history_frame.pack(fill=tk.BOTH, expand=True)

    history_columns = (
        "date",
        "original",
        "output",
        "format",
        "status",
        "error"
    )

    history_tree = ttk.Treeview(
        history_frame,
        columns=history_columns,
        show="headings"
    )

    history_tree.heading("date", text="Date")
    history_tree.heading("original", text="Original File")
    history_tree.heading("output", text="Output File")
    history_tree.heading("format", text="Format")
    history_tree.heading("status", text="Status")
    history_tree.heading("error", text="Error")

    history_tree.column("date", width=145, anchor=tk.W)
    history_tree.column("original", width=160, anchor=tk.W)
    history_tree.column("output", width=160, anchor=tk.W)
    history_tree.column("format", width=65, anchor=tk.CENTER)
    history_tree.column("status", width=80, anchor=tk.CENTER)
    history_tree.column("error", width=250, anchor=tk.W)

    history_scrollbar = ttk.Scrollbar(
        history_frame,
        orient=tk.VERTICAL,
        command=history_tree.yview
    )

    history_horizontal_scrollbar = ttk.Scrollbar(
        history_frame,
        orient=tk.HORIZONTAL,
        command=history_tree.xview
    )

    history_tree.configure(
        yscrollcommand=history_scrollbar.set,
        xscrollcommand=history_horizontal_scrollbar.set
    )

    history_tree.pack(
        side=tk.LEFT,
        fill=tk.BOTH,
        expand=True
    )

    history_scrollbar.pack(
        side=tk.RIGHT,
        fill=tk.Y
    )

    history_horizontal_scrollbar.pack(
        side=tk.BOTTOM,
        fill=tk.X
    )
    
    
    def refresh_history_table():

        # Clear existing table entries.
        for item in history_tree.get_children():
            history_tree.delete(item)

        # Display newest conversions first.
        for entry in reversed(history):

            status = entry.get("status", "Unknown")

            history_tree.insert(
                "",
                tk.END,
                values=(
                    entry.get("date", ""),
                    entry.get("original_file", ""),
                    entry.get("output_file", ""),
                    entry.get("format", ""),
                    status,
                    entry.get("error", "")
                ),
                tags=(status.lower(),)
            )

        # Colour successful and failed conversions.
        history_tree.tag_configure(
            "success",
            foreground="green"
        )

        history_tree.tag_configure(
            "failed",
            foreground="red"
        )


    def clear_history():

        if not history:
            messagebox.showinfo(
                "History is empty",
                "There are no conversion records to clear."
            )
            return

        confirm = messagebox.askyesno(
            "Clear History",
            "Are you sure you want to delete all conversion history?"
        )

        if not confirm:
            return

        previous_history = history.copy()
        history.clear()

        try:
            save_history(history)

        except OSError as error:
            history.extend(previous_history)

            messagebox.showerror(
                "Clear failed",
                f"Could not clear conversion history:\n{error}"
            )
            return

        refresh_history_table()

        messagebox.showinfo(
            "History cleared",
            "Conversion history has been cleared."
        )


    # Clear History button
    history_button_frame = ttk.Frame(history_tab)
    history_button_frame.pack(
        fill=tk.X,
        pady=(10, 0)
    )

    clear_history_button = ttk.Button(
        history_button_frame,
        text="Clear History",
        command=clear_history
    )
    clear_history_button.pack(side=tk.RIGHT)

    # Load existing history into the table.
    refresh_history_table()

    # --------------------------------------------------
    # Settings tab functions
    # --------------------------------------------------
    
    def save_admin_settings():

        try:
            workers_value = max_workers.get()
        except (tk.TclError, ValueError):
            messagebox.showerror(
                "Invalid setting",
                "Please enter a valid number of workers."
            )
            return

        if not 1 <= workers_value <= 10:
            messagebox.showerror(
                "Invalid setting",
                "The number of workers must be between 1 and 10."
            )
            return

        settings["max_workers"] = workers_value

        try:
            save_settings(settings)

            messagebox.showinfo(
                "Settings saved",
                f"Maximum simultaneous conversions set to {workers_value}."
            )

        except OSError as error:
            messagebox.showerror(
                "Save failed",
                f"Could not save admin settings:\n{error}"
            )

    def browse_output_folder():

        folder = filedialog.askdirectory(
            title="Choose output destination",
            initialdir=output_folder.get() or str(Path.home())
        )

        if folder:
            output_folder.set(folder)

    def save_output_settings():

        folder = output_folder.get().strip()
        
        settings["output_format"] = output_format.get()
        settings["jpeg_quality"] = jpeg_quality.get()
        settings["png_compression"] = png_compression.get()

        if not folder:
            messagebox.showwarning(
                "Missing folder",
                "Please choose an output folder first."
            )
            return

        if not Path(folder).is_dir():
            messagebox.showerror(
                "Invalid folder",
                "The selected output folder does not exist."
            )
            return

        settings["output_folder"] = folder

        try:
            save_settings(settings)

            messagebox.showinfo(
                "Settings saved",
                "Your output destination has been saved."
            )

        except OSError as error:
            messagebox.showerror(
                "Save failed",
                f"Could not save settings:\n{error}"
            )

   
    # --------------------------------------------------
    # Settings tab interface
    # --------------------------------------------------

    settings_title = ttk.Label(
        settings_tab,
        text="Conversion Settings",
        font=("Segoe UI", 14, "bold")
    )
    settings_title.pack(anchor=tk.W, pady=(5, 10))

    # Output destination

    output_label = ttk.Label(
        settings_tab,
        text="Output destination:"
    )
    output_label.pack(anchor=tk.W, pady=(0, 8))

    output_frame = ttk.Frame(settings_tab)
    output_frame.pack(fill=tk.X, pady=5)

    output_entry = ttk.Entry(
        output_frame,
        textvariable=output_folder
    )
    output_entry.pack(
        side=tk.LEFT,
        fill=tk.X,
        expand=True,
        padx=(0, 10)
    )

    browse_button = ttk.Button(
        output_frame,
        text="Browse",
        command=browse_output_folder
    )
    browse_button.pack(side=tk.RIGHT)

    # Output format

    format_label = ttk.Label(
        settings_tab,
        text="Output format:"
    )
    format_label.pack(anchor=tk.W, pady=(10, 5))

    format_dropdown = ttk.Combobox(
        settings_tab,
        textvariable=output_format,
        values=["JPG", "PNG"],
        state="readonly",
        width=15
    )
    format_dropdown.pack(anchor=tk.W)

    # JPEG quality

    quality_label = ttk.Label(
        settings_tab,
        text="JPEG quality (50-100):"
    )
    quality_label.pack(anchor=tk.W, pady=(10, 5))

    quality_frame = ttk.Frame(settings_tab)
    quality_frame.pack(anchor=tk.W)

    quality_spinbox = ttk.Spinbox(
        quality_frame,
        from_=50,
        to=100,
        textvariable=jpeg_quality,
        width=8
    )
    quality_spinbox.pack(side=tk.LEFT)

    quality_description = ttk.Label(
        quality_frame,
        text="Higher quality = larger files",
    )
    quality_description.pack(
        side=tk.LEFT,
        padx=10
    )

    # PNG compression

    png_compression_label = ttk.Label(
        settings_tab,
        text="PNG compression:"
    )
    png_compression_label.pack(anchor=tk.W, pady=(10, 5))

    png_compression_dropdown = ttk.Combobox(
        settings_tab,
        textvariable=png_compression,
        values=[1, 3, 6, 9],
        state="readonly",
        width=15
    )
    png_compression_dropdown.pack(anchor=tk.W)

    png_compression_description = ttk.Label(
        settings_tab,
        text="Lower = faster conversion | Higher = smaller files"
    )
    png_compression_description.pack(anchor=tk.W, pady=(5, 0))

    # Bottom controls - keep settings actions visible

    settings_bottom_frame = ttk.Frame(settings_tab)
    settings_bottom_frame.pack(
        side=tk.BOTTOM,
        fill=tk.X,
        pady=(10,5)
    )
    
    # Save settings

    save_button = ttk.Button(
        settings_bottom_frame,
        text="Save Settings",
        command=save_output_settings
    )
    save_button.pack(side=tk.LEFT, padx=(0,10), pady=5)

    admin_access_button = ttk.Button(
        settings_bottom_frame,
        text="Unlock Admin Settings",
        command=unlock_admin
    )
    admin_access_button.pack(side=tk.LEFT, pady=5)
    
    # --------------------------------------------------
    # Admin tab interface
    # --------------------------------------------------

    admin_title = ttk.Label(
        admin_tab,
        text="Admin Settings",
        font=("Segoe UI", 14, "bold")
    )
    admin_title.pack(anchor=tk.W, pady=(10, 20))

    workers_label = ttk.Label(
        admin_tab,
        text="Maximum simultaneous conversions:"
    )
    workers_label.pack(anchor=tk.W, pady=(10, 5))

    workers_spinbox = ttk.Spinbox(
        admin_tab,
        from_=1,
        to=10,
        textvariable=max_workers,
        width=8
    )
    workers_spinbox.pack(anchor=tk.W)

    workers_description = ttk.Label(
        admin_tab,
        text="Choose between 1 and 10 concurrent conversions."
    )
    workers_description.pack(anchor=tk.W, pady=5)
    
    admin_save_button = ttk.Button(
        admin_tab,
        text="Save Admin Settings",
        command=save_admin_settings
    )
    admin_save_button.pack(anchor=tk.W, pady=20)

    # --------------------------------------------------
    # Start application
    # --------------------------------------------------

    root.mainloop()


# --------------------------------------------------
# Application entry point
# --------------------------------------------------

if __name__ == "__main__":
    main()
