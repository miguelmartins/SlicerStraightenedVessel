# Straightened Vessel for 3D Slicer

Explore a coronary artery from its starting point to a branch tip. Open a 3D vessel segmentation to see a straightened view, four linked cross-sections, a radius plot and the original vessel tree in 3D. Add the matching CT for context or a second mask to compare two segmentations along the same path.

**[Download the plugin ZIP](https://github.com/miguelmartins/SlicerStraightenedVessel/releases/download/v1.0.0/StraightenedVessel-1.0.0.zip)** · [Illustrated setup guide (PDF)](https://github.com/miguelmartins/SlicerStraightenedVessel/releases/download/v1.0.0/StraightenedVessel-1.0.0-Guide.pdf) · [Releases](https://github.com/miguelmartins/SlicerStraightenedVessel/releases)

![ImageCAS-X case 114 in Straightened Vessel, with a straightened left coronary artery, four cross-sections, a radius plot and the selected path in 3D](guide/imagecas-x-114.png)

*ImageCAS-X case 114. The plugin traced a 170 mm path through the left coronary tree from the segmentation mask. The pink marker links cross-section B to the same position, 61 mm along the path, in the straightened view, radius plot and 3D tree.*

## Install

Use the same ZIP on Windows, macOS or Linux. The plugin uses the Python packages bundled with [3D Slicer](https://download.slicer.org/). Installation and restart were tested with Slicer 5.12.4 on Linux.

1. Install and open **3D Slicer**.
2. Extract **StraightenedVessel-1.0.0.zip** somewhere permanent, such as Documents. Keep the extracted folder intact.
3. Drag the **StraightenedVessel** folder containing `StraightenedVessel.py` into Slicer's main window. Select **Add Python scripted modules to the application** if prompted and click **OK**.
4. Keep **StraightenedVessel** and **Additional module paths** checked. Leave **Enable developer mode** off, then click **Yes**.
5. In the **Modules** menu, choose **Cardiac → Straightened Vessel**. Click **Try synthetic demo** to explore generated vessels without downloading a dataset.

If dragging the folder does nothing, add it under **Edit → Application Settings → Modules → Additional module paths** and restart Slicer. See [Slicer's module installation instructions](https://slicer.readthedocs.io/en/v5.12.0/developer_guide/extensions.html#run-slicer-with-your-custom-modules).

## Use your own data

In **Inputs**, click **Open...** next to each field you want to use, then click **Straighten**. Set unused fields to **None**.

| Field | What to open | Original ImageCAS example |
| --- | --- | --- |
| **Mask** | Required 3D vessel segmentation. All positive labels are combined. | `114.label.nii.gz` |
| **CT** | Optional matching scan. | `114.img.nii.gz` |
| **Compare with** | Optional second segmentation for the same scan. | `114.coronary.nii.gz` from ImageCAS-X |

Use a vessel-only mask. The plugin traces the mask and does not segment a CT automatically. The volumes must align in physical space. You can open individual NIfTI files from any folder.

**Optional ImageCAS-X browser.** If you have both datasets, expand **ImageCAS-X → Choose datasets folder...** and select the parent of `imagecas_extracted` and `imagecasx_extracted`. The plugin pairs files such as `imagecas_extracted/1-200/114.img.nii.gz` and `imagecasx_extracted/segmentations/114.coronary.nii.gz`. Choose a number and click **Open case**.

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
