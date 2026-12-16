# Install the QuPath extension

Run the tools of your LabConstrictor apps from QuPath: one window lists every installed app, you pick a tool and press Run, and outlines and points come back as annotations on your image.

![QuPath with an H&E image: nuclei found by the StarDist2D app are drawn as annotations, next to the LabConstrictor tools window](https://raw.githubusercontent.com/CellMigrationLab/LabConstrictor-QuPath/main/docs/img/qupath-stardist.png)

## What you need

- [QuPath](https://qupath.github.io) 0.7. Older QuPath versions are not supported.
- At least one LabConstrictor app that works in QuPath. The [App Centre](https://cellmigrationlab.github.io/LabConstrictor-Site/apps/?host=qupath) lists them. Installing the app and installing this extension are two separate steps: the app's installer registers the app on your computer, which is how the extension finds it.
- An internet connection while you install or update the extension.
- Nothing else: you do not need Java or Python of your own.

## Install

QuPath installs the extension from the LabConstrictor catalog, a list of every released version. You add the catalog once; after that, QuPath also tells you when a new version comes out. The current version is `v0.1.0`.

1. **Open the extension manager.** In QuPath, choose **Extensions > Manage extensions**.
2. **Add the LabConstrictor catalog.** Click **Manage extension catalogs**. Paste this address into **Catalog URL** and click **Add**:
   ```
   https://github.com/CellMigrationLab/qupath-catalog-labconstrictor
   ```
   Close the catalog window. You do this only once.
3. **Install the extension.** **LabConstrictor** is now in the list. Click its **Install extension** button (**+**). **Version to install** shows the newest version: click **Install**.
4. **Restart QuPath.** Close QuPath and start it again.

> [!IMPORTANT]
> **Installed an earlier version by hand?** If you once dragged a `labconstrictor-qupath-….jar` file onto QuPath, delete that file before you install from the catalog, or QuPath may keep running the old version. In **Extensions > Manage extensions** it is listed under **Manually installed extensions**: click **Open extension directory**, delete the file, and restart QuPath.

## Update

When a new version is in the catalog, QuPath tells you. It checks when it starts (at most every 12 hours, unless you turned automatic update checks off in its preferences) and when you choose **Help > Check for updates**. Nothing changes until you update:

1. Choose **Extensions > Manage extensions**. LabConstrictor says **(update available)**.
2. Click its **Update extension** button, then **Update**.
3. Restart QuPath.

> [!TIP]
> **Use the version an analysis was made with.** Every version from `v0.1.0` on stays in the catalog. To repeat an analysis exactly, choose that version under **Version to install**. To see which version you have, click LabConstrictor's **Update extension** button: the window shows **Current version**. Close it to change nothing.

> [!TIP]
> **Without the extension manager.** On a computer that cannot reach GitHub, download `labconstrictor-qupath-<version>.jar` from the [Releases page](https://github.com/CellMigrationLab/LabConstrictor-QuPath/releases) elsewhere, drag it onto the QuPath window and restart QuPath. QuPath then does not tell you about updates: replace the file yourself. If you cannot install a jar at all, open the single file `LabConstrictorTools-all.groovy` of the same release in QuPath's Script Editor and run it.

## Open it

1. Open an image in QuPath.
2. Choose **Extensions > LabConstrictor tools...**
3. Pick an app, then a tool. The form shows the tool's settings; hover over an **ⓘ** to read what a setting means.
4. Press **Run**.

![The LabConstrictor tools window in QuPath, showing the form of a tool](https://raw.githubusercontent.com/CellMigrationLab/LabConstrictor-QuPath/main/docs/img/qupath-form.png)

> [!TIP]
> **Good to know.**
>
> - An image input can be the image open in QuPath, another image of the open project, or a file.
> - For a large image, choose the **Image area** to send: the whole image, the selected annotations, or what the viewer shows. Results come back on the right place of the slide. An area of more than 100 million pixels is refused with a message, never shrunk silently: choose a smaller area.
> - Outlines and points found in the open image become annotations, named and classified after the app and the result (for example `StarDist2D:stardist_outlines`). When a tool finds more than 50 outlines they get no names, so that the names do not hide the image.
> - When you run a tool again, it replaces only the annotations it drew itself. Your own annotations are never removed.
> - Tables, values, messages and result images open in a results window. A result image has an **Open in QuPath** button.
> - The files a tool writes go to a folder under `~/.labconstrictor/results`. Only the newest 20 result folders are kept, older ones are deleted automatically: copy a result you want to keep to a folder of your own.
> - A progress bar and a **Cancel** button are there while a tool runs.
> - A pixel-size setting is filled in from the image when the image says its pixel size. If it does not, the field stays empty and you type the value.
> - A number outside the allowed range is refused with a message such as `'Threshold' must be <= 10`. It is never changed to fit.
> - If you install another app while QuPath is open, press **Rescan apps**.

## Check that it worked

1. Install the [Playground](https://cellmigrationlab.github.io/LabConstrictor-Site/apps/labconstrictor-playground/) app.
2. In QuPath, choose **Extensions > LabConstrictor tools...** If the window was already open, press **Rescan apps**.
3. Pick **LabConstrictor Playground**, then its **Feature tour** tool. Do not choose an image: the tool makes its own small demo image.
4. Press **Run**.

You should get the message "Found 16 blob(s)" and a results window with a label image and tables.

## If something does not work

- **No menu entry.** The extension needs QuPath 0.7 (**Help > About** shows your version). Check that **Extensions > Manage extensions** lists LabConstrictor as installed, then restart QuPath.
- **Adding the catalog fails.** Check the address: it is `https://github.com/CellMigrationLab/qupath-catalog-labconstrictor`, with nothing after it. QuPath needs to reach github.com; a network that blocks it (some institute proxies do) stops the catalog from loading. Use the steps *Without the extension manager* above instead.
- **"This extension is not compatible with the current version of the software".** Your QuPath is not 0.7. Each version of the extension is listed for the QuPath version it was tested with.
- **An old version still runs after you installed or updated from the catalog.** A jar you installed by hand is still in the extensions folder, and QuPath may load it instead. Delete it, as *Installed an earlier version by hand?* above says, and restart QuPath.
- **"No LabConstrictor app is registered on this machine".** Install a LabConstrictor app, then press **Rescan apps**.
- **An app is missing from the list.** Press **Rescan apps**: the list of skipped apps says why. The app may not offer its tools in QuPath, it may have been installed with an old installer (install its newest version), or it may need a newer version of this extension (the message names the version to get).
- **A run fails.** The status line says what failed; **Details...** shows the full report. The log file is `~/.labconstrictor/logs/labconstrictor.log`.
- **You opened another image while a tool was running.** The results are not drawn on the new image; the status line says where the result files are.
- **You wonder where results are kept.** In `~/.labconstrictor/results` and `~/.labconstrictor/runs`. The newest 20 results and 50 run records are kept; older folders that LabConstrictor made are removed automatically.
- **You want to know which apps are found.** [Check an installed app](https://cellmigrationlab.github.io/LabConstrictor-Site/guides/tools-install/) shows the commands that list the registered apps and say what is wrong with one.
- **You want to report a bug.** Open an [issue](https://github.com/CellMigrationLab/LabConstrictor-QuPath/issues) with what you ran and what you saw.

How the extension works, rule by rule: [QuPath extension reference](https://cellmigrationlab.github.io/LabConstrictor-Site/guides/qupath-reference/). Source code and issues: [LabConstrictor-QuPath](https://github.com/CellMigrationLab/LabConstrictor-QuPath).
