"""Edit a persistent segmentation in scan coordinates. Never resample a CPR back to the scan."""

from pathlib import Path

import numpy as np
import slicer
import vtk

ORIGINAL = "StraightenedVessel.Original"
EDITABLE = "StraightenedVessel.Editable"
LABEL = "StraightenedVessel.Label"


def is_copy(node):
    return node is not None and node.GetAttribute(EDITABLE) == "1"


def working_copy(mask):
    """Keep the original data, including all its individual labels, separate from the editor."""
    if is_copy(mask):
        return mask
    node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", mask.GetName() + " (edit)")
    try:
        node.CreateDefaultDisplayNodes()
        node.GetDisplayNode().SetVisibility(False)
        node.SetNodeReferenceID(ORIGINAL, mask.GetID())
        node.SetAttribute(EDITABLE, "1")
        if mask.IsA("vtkMRMLSegmentationNode"):
            node.GetSegmentation().DeepCopy(mask.GetSegmentation())
            if not node.CreateBinaryLabelmapRepresentation():
                raise ValueError("This segmentation could not be converted to a binary label map.")
        else:
            _import_volume(mask, node)
        return node
    except Exception:
        slicer.mrmlScene.RemoveNode(node)
        raise


def _import_volume(mask, node):
    # A private copy also handles masks loaded as scalar volumes. Slicer's merged label map
    # uses signed shorts. Reject unsupported values instead of silently mapping them to other labels.
    data = slicer.util.arrayFromVolume(mask)
    if data.min() < 0 or data.max() > 32767 or not np.array_equal(data, data.astype(np.uint16)):
        raise ValueError("Editing needs an integer vessel mask with background 0 and labels 1–32767.")
    temporary = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode")
    try:
        temporary.CopyOrientation(mask)
        slicer.util.updateVolumeFromArray(temporary, data.astype(np.uint8 if data.max() < 256 else np.uint16))
        node.SetReferenceImageGeometryParameterFromVolumeNode(mask)
        if not slicer.modules.segmentations.logic().ImportLabelmapToSegmentationNode(temporary, node):
            raise ValueError("Could not import the mask into Segment Editor.")
        segments = node.GetSegmentation()
        for i in range(segments.GetNumberOfSegments()):
            segment = segments.GetNthSegment(i)
            value = segment.GetLabelValue()
            # Slicer can reassign internal values when it combines or separates layers.
            segment.SetTag(LABEL, str(value))
            segment.SetName(f"Label {value}")
    finally:
        slicer.mrmlScene.RemoveNode(temporary)


def _merged(node):
    """Merge onto the original full grid. Slicer's default export renumbers sparse labels."""
    segmentation = node.GetSegmentation()
    if not segmentation.GetNumberOfSegments():
        raise ValueError("The working copy has no segments.")
    if segmentation.GetNumberOfLayers() > 1:
        raise ValueError("Multiple layers may overlap. Save as .seg.nrrd to keep all layers.")
    ids, values = vtk.vtkStringArray(), vtk.vtkIntArray()
    used = set()
    for i in range(segmentation.GetNumberOfSegments()):
        ids.InsertNextValue(segmentation.GetNthSegmentID(i))
        segment = segmentation.GetNthSegment(i)
        tag = vtk.mutable("")
        value = int(tag.get()) if segment.GetTag(LABEL, tag) else segment.GetLabelValue()
        if value in used or not 1 <= value <= 32767:
            raise ValueError("Labels are ambiguous or outside 1–32767. Save as .seg.nrrd to keep them.")
        used.add(value)
        values.InsertNextValue(value)
    result = slicer.vtkOrientedImageData()
    if not node.GenerateMergedLabelmapForAllSegments(
            result, slicer.vtkSegmentation.EXTENT_REFERENCE_GEOMETRY, None, ids, values):
        raise ValueError("Could not merge this segmentation. Save as .seg.nrrd instead.")
    return result


def save_copy(node, filename):
    """Export without assigning a new storage path to any scene node."""
    if not is_copy(node):
        raise ValueError("Select the edited copy first.")
    path = Path(filename).resolve()
    for storage in slicer.util.getNodesByClass("vtkMRMLStorageNode"):
        source = storage.GetFileName()
        if source and (Path(source).resolve() == path or
                       (path.exists() and Path(source).exists() and path.samefile(source))):
            raise ValueError("That file is already loaded in Slicer. Choose a new filename.")
    if node.GetParentTransformNode():
        raise ValueError("Harden the transform before exporting.")
    if path.name.lower().endswith(".seg.nrrd"):
        success = slicer.util.exportNode(node, str(path), {})
    elif path.name.lower().endswith((".nii.gz", ".nii")):
        merged = _merged(node)
        temporary = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode")
        try:
            slicer.modules.segmentations.logic().CreateLabelmapVolumeFromOrientedImageData(merged, temporary)
            success = slicer.util.exportNode(temporary, str(path), {})
        finally:
            slicer.mrmlScene.RemoveNode(temporary)
    else:
        raise ValueError("Use a filename ending in .nii.gz, .nii or .seg.nrrd.")
    if not success:
        raise OSError(f"Could not write {path}")
