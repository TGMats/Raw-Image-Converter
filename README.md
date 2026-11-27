# Raw Image Converter

A desktop application for batch converting camera RAW images into high-quality JPG or PNG files.

Raw Image Converter supports Windows and macOS, with local image processing powered by [rawpy](https://github.com/letmaik/rawpy) and Pillow.

## Supported RAW formats

| Format | Camera manufacturer |
|---|---|
| CR3 | Canon |
| RAF | Fujifilm |
| ARW | Sony |

RAW compatibility can vary by camera model and the LibRaw version used by rawpy.

## Features

- Batch convert RAW photos to JPG or PNG
- Import individual files, entire folders or drag and drop files
- Adjustable JPEG quality and PNG compression
- Custom filename prefixes
- Automatic duplicate filename protection
- Multi-threaded conversion
- Conversion progress and estimated time remaining
- Cancel an ongoing batch
- Image preview with zoom
- Conversion history and saved settings
- Automatically open the output folder after conversion

## Windows

### Requirements

- Windows
- Python 3.13
- rawpy
- Pillow
- tkinterdnd2

### Run from source

Clone the repository:

```powershell
git clone https://github.com/TGMats/Raw-Image-Converter.git
cd Raw-Image-Converter
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the dependencies:

```powershell
pip install rawpy pillow tkinterdnd2
```

Start the application:

```powershell
python main.py
```

## macOS

The macOS version has been tested on an Apple Silicon Mac (M3).

### Requirements

- macOS
- Homebrew
- Python 3.13
- Tcl/Tk support
- rawpy
- Pillow
- tkinterdnd2
- PyInstaller (for building the standalone application)

Install Python and Tkinter using Homebrew:

```bash
brew install python@3.13
brew install python-tk@3.13
```

Clone the repository:

```bash
git clone https://github.com/TGMats/Raw-Image-Converter.git
cd Raw-Image-Converter
```

Create and activate a virtual environment:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
```

Install the dependencies:

```bash
python -m pip install rawpy Pillow tkinterdnd2 pyinstaller
```

Start the application:

```bash
python main.py
```

### Build the macOS application

The macOS build uses a separate PyInstaller specification to keep the Windows build configuration unchanged.

Run:

```bash
python -m PyInstaller --clean --noconfirm "Raw Image Converter macOS.spec"
```

The standalone application will be generated in:

```text
dist/Raw Image Converter.app
```

### Create a DMG installer

After building the application, create a temporary folder containing the app and an Applications shortcut:

```bash
mkdir -p dmg_temp
cp -R "dist/Raw Image Converter.app" dmg_temp/
ln -s /Applications dmg_temp/Applications
```

Create the DMG:

```bash
hdiutil create \
  -volname "Raw Image Converter" \
  -srcfolder dmg_temp \
  -ov \
  -format UDZO \
  "Raw Image Converter.dmg"
```

The installer can then be distributed as a `.dmg` file. Users can drag the application into their Applications folder.

**Distribution note:** The current macOS build has not yet been signed and notarised with an Apple Developer ID. macOS may therefore display a security warning when launching the application.

## How it works

Select your RAW photos or add a folder, choose JPG or PNG, adjust the output settings and start the conversion. Images are processed locally on your computer.

## Author

**Tomás Matias**