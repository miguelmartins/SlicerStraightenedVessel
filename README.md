# Straightened Vessel for 3D Slicer

Explore a coronary artery from its starting point to a branch tip and correct the segmentation in Slicer’s Segment Editor. Open a 3D vessel segmentation to see a straightened view, four linked cross-sections, a radius plot and the original vessel tree in 3D. Add the matching CT for context or a second mask to compare two segmentations along the same path.

**[Download the plugin ZIP](https://github.com/miguelmartins/SlicerStraightenedVessel/releases/download/v1.1.0/StraightenedVessel-1.1.0.zip)** · [Illustrated setup guide (PDF)](https://github.com/miguelmartins/SlicerStraightenedVessel/releases/download/v1.1.0/StraightenedVessel-1.1.0-Guide.pdf) · [Releases](https://github.com/miguelmartins/SlicerStraightenedVessel/releases)

![ImageCAS-X case 114 in Straightened Vessel, with a straightened left coronary artery, four cross-sections, a radius plot and the selected path in 3D](guide/imagecas-x-114.png)

*ImageCAS-X case 114. The plugin traced a 170 mm path through the left coronary tree from the segmentation mask. The pink marker links cross-section B to the same position, 61 mm along the path, in the straightened view, radius plot and 3D tree.*

## Install

Use the same ZIP on Windows, macOS or Linux. The plugin uses the Python packages bundled with [3D Slicer](https://download.slicer.org/). Installation and restart were tested with Slicer 5.12.4 on Linux.

1. Install and open **3D Slicer**.
2. Extract **StraightenedVessel-1.1.0.zip** somewhere permanent, such as Documents. Keep the extracted folder intact.
3. Drag the **StraightenedVessel** folder containing `StraightenedVessel.py` into Slicer's main window. Select **Add Python scripted modules to the application** if prompted and click **OK**.
4. Keep **StraightenedVessel** and **Additional module paths** checked. Leave **Enable developer mode** off, then click **Yes**.
5. In the **Modules** menu, choose **Cardiac → Straightened Vessel**. Click **Try synthetic demo** to explore generated vessels without downloading a dataset.

If dragging the folder does nothing, add it under **Edit → Application Settings → Modules → Additional module paths** and restart Slicer. See [Slicer's module installation instructions](https://slicer.readthedocs.io/en/v5.12.0/developer_guide/extensions.html#run-slicer-with-your-custom-modules).

**Upgrading from 1.0?** Close Slicer and replace the old **StraightenedVessel** folder with the newly extracted one in the same location. Restart Slicer. Look for **Edit mask in Segment Editor** under **Vessel**.

## Use your own data

In **Inputs**, click **Open...** next to each field you want to use, then click **Straighten**. Set unused fields to **None**.

| Field | What to open | Original ImageCAS example |
| --- | --- | --- |
| **Mask** | Required 3D vessel segmentation. The preview combines all positive labels. Editing keeps them separate. | `114.label.nii.gz` |
| **CT** | Optional matching scan. | `114.img.nii.gz` |
| **Compare with** | Optional second segmentation for the same scan. | `114.coronary.nii.gz` from ImageCAS-X |

Use a vessel-only mask. The plugin traces the mask and does not segment a CT automatically. The volumes must align in physical space. Open individual NIfTI or Slicer segmentation (`.seg.nrrd`) files from any folder.

**Optional ImageCAS-X browser.** If you have both datasets, expand **ImageCAS-X → Choose datasets folder...** and select the parent of `imagecas_extracted` and `imagecasx_extracted`. The plugin pairs files such as `imagecas_extracted/1-200/114.img.nii.gz` and `imagecasx_extracted/segmentations/114.coronary.nii.gz`. Choose a number and click **Open case**.

## Edit a segmentation

Start with **Try synthetic demo** to practice. The long strip is a preview. Segment Editor lets you correct the primary mask on its original 3D grid, even without a CT or centerline file.

1. Choose a **Tree** and **Path**. Scroll over **B** until its pink marker reaches the spot you want to change.
2. Click **Edit mask in Segment Editor** under **Vessel**. If it is disabled, click **Straighten** first. Slicer opens four views centered on A–D. The pink B view is at the top right.
3. Check that **Segmentation** ends in **(edit)**. Select **Label 1** for the demo. For multiple labels, match the row color to the area you want to edit. For example, on ImageCAS-X case 114, the center of B at 61 mm along the first left path is **Label 2**.
4. **To add to the mask**, select **Paint**. Use a small **Diameter**. Start inside the colored area in B and drag out across the edge. You should see the color extend. The green **+ Add** button creates a separate segment, so leave it alone when extending the existing label.
5. **To remove from the mask**, choose **Erase** and brush over the excess. Press **Z** to undo a stroke or **Y** to redo it. With several labels, check **Masking → Modify other segments** in [Segment Editor](https://slicer.readthedocs.io/en/v5.12.0/user_guide/modules/segmenteditor.html). The **Overwrite all** setting can replace other labels under your brush.
6. Click **Return to Straightened Vessel** at the top left. The module recalculates the centerline, outlines, 3D tree and radius plot. Check the path, especially after changing a branch. Click **Edit mask in Segment Editor** again to continue on the same copy.
7. Click **Save edited mask...** and give the file a new name. Use `vessel-edited.nii.gz` for a label map or `vessel-edited.seg.nrrd` to keep segment names, colors and overlapping layers. Reopen either with **Mask → Open...** and click **Straighten**.

![Slicer Segment Editor showing the synthetic working copy, Paint and the Return to Straightened Vessel button](guide/editor.png)

*In this practice stroke at 35 mm, Paint extends the green label to the right in B. Press Z to see the original edge again.*

The original mask and **Compare with** stay intact. To compare before and after, leave the **(edit)** copy under **Mask**, select the original under **Compare with** and click **Straighten**. Save the copy before closing Slicer. **Save the view as an image...** exports a screenshot only.

**Tips.** Move A–D in Straightened Vessel to follow the curved path. Scrolling in Segment Editor moves through parallel slices in the scan. Without a CT, the gray background shows the starting mask and the colored overlay shows your corrections. For NIfTI editing, use a mask with background 0 and integer labels 1–32767. Existing label numbers are preserved.

## Explore the views

- Scroll on any image **A–D** or drag its slider. The matching line on the long view and graph moves with the ring in 3D.
- Change **Tree** or **Path** to follow a different branch. Drag the 3D view to rotate it.
- Check the estimated start point. Use **Pick the ostium in the 3D view** to correct it.
- Click **Save the view as an image...** to export a PNG. Check visible filenames and annotations before sharing.

Blue and orange show the mask outlines and the radius of a circle with the same cross-sectional area. Green shows the estimated distance from the centerline to the primary mask boundary. Branches can increase the apparent radius, and gaps up to 5 mm may be bridged when tracing a path. The long view stretches across the vessel to fill the window.

**For research use only.** Automatic start points and tree labels assume coronary anatomy. Inspect the path, any bridged gaps and alignment before interpreting the plot.

## Example image credits

The case 114 figure is a straightened reformation and 3D rendering created in 3D Slicer from two public datasets.

- CT scan from [ImageCAS](https://www.kaggle.com/datasets/xiaoweixumedicalai/imagecas) by Zeng et al. ([CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)).
- Coronary segmentation from [ImageCAS-X v3](https://doi.org/10.5281/zenodo.23894668) by Kit Mills Bransby and Rasmus Reinhold Paulsen ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## Development

From a checkout, register the `StraightenedVessel/` subfolder with Slicer. Run `python3 package.py` from the repository root to build the ZIP in `dist/`. The builder uses the standard library and an explicit list of files.

To open a mask directly after registering the module, run the following from the repository root with Slicer on your path.

```bash
Slicer --python-script straighten.py mask.nii.gz --image ct.nii.gz --compare second-mask.nii.gz
```

To run the synthetic tests, **start a fresh Slicer window**. The tests clear the scene. In Slicer's Python console run

```python
slicer.util.selectModule("StraightenedVessel")
slicer.modules.StraightenedVesselWidget.onReloadAndTest()
```
