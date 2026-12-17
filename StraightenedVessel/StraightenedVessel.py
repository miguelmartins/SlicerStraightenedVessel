"""Straightened Vessel for 3D Slicer. Open a vessel mask or try the synthetic demo."""

import os
from pathlib import Path

import ctk
import numpy as np
import qt
import slicer
import vtk
from slicer.i18n import tr as _
from slicer.ScriptedLoadableModule import (ScriptedLoadableModule, ScriptedLoadableModuleLogic,
                                           ScriptedLoadableModuleTest, ScriptedLoadableModuleWidget)
from slicer.util import VTKObservationMixin

from StraightenedVesselLib import __version__, demo, editing, geometry

# The colours of the notebook's dark figures.
MASK_COLOR, SECOND_COLOR, RADIUS_COLOR = "#3987e5", "#d95926", "#199e70"
IMAGE_WINDOW = (-200, 800)  # HU

# The cross-sections: name, colour, and where they start, as a fraction of the vessel's length.
SECTIONS = {"A": ("#f2c14e", 0.08), "B": ("#e87ba4", 0.30), "C": ("#9085e9", 0.55), "D": ("#e6e6e6", 0.80)}

LAYOUT_ID = 7816  # any number no other layout uses
EDIT_LAYOUT_ID = 7817


def _slice_xml(name, label, color, group=LAYOUT_ID):
    return f"""<view class="vtkMRMLSliceNode" singletontag="Straight{name}">
      <property name="orientation" action="default">Axial</property>
      <property name="viewlabel" action="default">{label}</property>
      <property name="viewcolor" action="default">{color}</property>
      <property name="viewgroup" action="default">{group}</property></view>"""


EDIT_LAYOUT = '<layout type="grid" rows="2" columns="2">' + "".join(
    f'<item row="{i // 2}" column="{i % 2}">{_slice_xml("Edit" + name, name, color, EDIT_LAYOUT_ID)}</item>'
    for i, (name, (color, _)) in enumerate(SECTIONS.items())) + '</layout>'


LAYOUT = f"""<layout type="vertical" split="true">
  <item splitSize="260">{_slice_xml("Long", "Straightened", "#888888")}</item>
  <item splitSize="420"><layout type="horizontal">
    {"".join(f"<item>{_slice_xml(name, name, color)}</item>" for name, (color, _start) in SECTIONS.items())}
  </layout></item>
  <item splitSize="400"><layout type="horizontal" split="true">
    <item splitSize="650"><view class="vtkMRMLPlotViewNode" singletontag="StraightRadius">
      <property name="viewlabel" action="default">Radius</property></view></item>
    <item splitSize="350"><view class="vtkMRMLViewNode" singletontag="Straight3D">
      <property name="viewlabel" action="default">Tree</property></view></item>
  </layout></item>
</layout>"""


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def imagecasx_cases(datasets):
    """Pair optional ImageCAS-X masks with ImageCAS CTs by case number."""
    if not datasets:
        return {}
    datasets = Path(datasets)
    masks = datasets / "imagecasx_extracted" / "segmentations"
    cases = {}
    if masks.is_dir():
        for ct in (datasets / "imagecas_extracted").glob("*/*.img.nii.gz"):
            number = ct.name.removesuffix(".img.nii.gz")
            mask = masks / f"{number}.coronary.nii.gz"
            if number.isdecimal() and mask.is_file() and ct.is_file():
                cases[int(number)] = (str(mask), str(ct))
    return cases


class StraightenedVessel(ScriptedLoadableModule):
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        parent.title = _("Straightened Vessel")
        parent.categories = ["Cardiac"]
        parent.dependencies = ["SegmentEditor"]
        parent.contributors = ["cct-ai-fm-benchmark"]
        parent.helpText = _(
            "Try the synthetic demo, or open a vessel mask and click Straighten. "
            "Scroll over A to D to move each cross-section. Blue shows the main mask, orange the "
            "comparison and green the estimated centerline radius. Edit a copy of the primary "
            "mask in Segment Editor, then return to refresh and save. For research use only. "
            "Version {version}").format(version=__version__)


class StraightenedVesselWidget(ScriptedLoadableModuleWidget, VTKObservationMixin):
    def __init__(self, parent=None):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        VTKObservationMixin.__init__(self)
        self.logic = None
        self.picked = None  # the point being placed on the ostium
        self.demoNodes = []
        self.editSession = None
        self.returnButton = None
        self.inputs = None

    def setup(self):
        ScriptedLoadableModuleWidget.setup(self)
        self.logic = StraightenedVesselLogic()

        self.demoButton = qt.QPushButton(_("Try synthetic demo"))
        self.demoButton.toolTip = _("Show two artificial vessel trees with an image and a comparison mask.")
        self.demoButton.connect("clicked()", self.onDemo)
        self.layout.addWidget(self.demoButton)

        # Preserve automatic discovery in the benchmark checkout. A standalone install
        # only looks for ImageCAS-X when the user explicitly chooses a folder.
        source = Path(__file__).resolve().parent.parent
        default = str(source.parent / "datasets") if source.name == "slicer_module" else ""
        folder = qt.QSettings().value("StraightenedVessel/Datasets", default)
        self.caseSection = ctk.ctkCollapsibleButton()
        self.caseSection.text = _("ImageCAS-X")
        self.layout.addWidget(self.caseSection)
        caseForm = qt.QFormLayout(self.caseSection)
        row = qt.QHBoxLayout()
        self.caseBox = qt.QComboBox()
        row.addWidget(self.caseBox, 1)
        self.caseButton = qt.QPushButton(_("Open case"))
        self.caseButton.connect("clicked()", self.onOpenCase)
        row.addWidget(self.caseButton)
        caseForm.addRow(_("Case"), row)
        folderButton = qt.QPushButton(_("Choose datasets folder..."))
        folderButton.connect("clicked()", self.onChooseFolder)
        caseForm.addRow(folderButton)
        self._setCases(imagecasx_cases(folder))
        self.caseSection.collapsed = not self.cases

        section = ctk.ctkCollapsibleButton()
        section.text = _("Inputs")
        self.layout.addWidget(section)
        form = qt.QFormLayout(section)
        self.maskSelector = self._input(form, _("Mask:"), _("Every label above 0 counts as vessel."), True)
        self.imageSelector = self._input(form, _("CT (optional):"), _("The image drawn behind the mask."), False)
        self.secondSelector = self._input(form, _("Compare with:"),
                                          _("Optional second mask, sampled along the first one's vessel."), True)
        self.applyButton = qt.QPushButton(_("Straighten"))
        form.addRow(self.applyButton)

        section = ctk.ctkCollapsibleButton()
        section.text = _("Vessel")
        self.layout.addWidget(section)
        form = qt.QFormLayout(section)
        self.treeBox, self.branchBox = qt.QComboBox(), qt.QComboBox()
        self.treeBox.toolTip = _("The mask's vessel trees. Left and right are guessed from where they start.")
        self.branchBox.toolTip = _("The paths from the ostium to each tip, the longest first.")
        form.addRow(_("Tree:"), self.treeBox)
        form.addRow(_("Path:"), self.branchBox)
        self.ostiumButton = qt.QPushButton(_("Pick the ostium in the 3D view"))
        self.ostiumButton.toolTip = _("If the vessel starts at the wrong end, click where it should start.")
        form.addRow(self.ostiumButton)
        self.editButton = qt.QPushButton(_("Edit mask in Segment Editor"))
        self.editButton.toolTip = _("Use Paint to add or Erase to remove from a copy of the primary mask at A–D.")
        form.addRow(self.editButton)
        self.exportButton = qt.QPushButton(_("Save edited mask..."))
        self.exportButton.toolTip = _("Save the edited segmentation as a new NIfTI or Slicer segmentation file.")
        form.addRow(self.exportButton)
        self.saveButton = qt.QPushButton(_("Save the view as an image..."))
        form.addRow(self.saveButton)
        self.status = qt.QLabel()
        self.status.wordWrap = True
        form.addRow(self.status)
        self.layout.addStretch(1)

        self.applyButton.connect("clicked()", self.onApply)
        self.treeBox.connect("activated(int)", self.onTree)
        self.branchBox.connect("activated(int)", self.onBranch)
        self.ostiumButton.connect("clicked()", self.onPickOstium)
        self.editButton.connect("clicked()", self.onEdit)
        self.exportButton.connect("clicked()", self.onExport)
        self.saveButton.connect("clicked()", self.onSave)
        self.maskSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onMaskChanged)
        for selector in (self.imageSelector, self.secondSelector):
            selector.connect("currentNodeChanged(vtkMRMLNode*)", self._updateButtons)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndCloseEvent, self.onSceneClosed)
        self._updateButtons()

    def _input(self, form, label, toolTip, isMask):
        """A selector of loaded nodes with a button that loads one from a file."""
        selector = slicer.qMRMLNodeComboBox()
        selector.nodeTypes = (["vtkMRMLLabelMapVolumeNode", "vtkMRMLSegmentationNode", "vtkMRMLScalarVolumeNode"]
                              if isMask else ["vtkMRMLScalarVolumeNode"])
        selector.addEnabled = selector.removeEnabled = False
        # A CT loaded first must never be selected automatically as the vessel mask.
        selector.noneEnabled = True
        selector.setMRMLScene(slicer.mrmlScene)
        selector.toolTip = toolTip
        selector.sizeAdjustPolicy = qt.QComboBox.AdjustToMinimumContentsLengthWithIcon  # not to the name
        button = qt.QPushButton(_("Open..."))
        button.connect("clicked()", lambda: self.onOpen(selector, isMask))
        row = qt.QHBoxLayout()
        row.addWidget(selector, 1)
        row.addWidget(button)
        form.addRow(label, row)
        selector.setCurrentNode(None)
        return selector

    def cleanup(self):
        self._endEdit()
        if self.returnButton:
            self.returnButton.deleteLater()
        self.removeObservers()
        self.logic.close()

    def onSceneClosed(self, caller, event):
        self._endEdit()
        self.inputs = None
        self.logic.forget()
        self.picked = None
        self.demoNodes.clear()
        for box in (self.treeBox, self.branchBox):
            box.clear()
        self.status.text = ""
        self._updateButtons()

    def _selection(self):
        return tuple(selector.currentNode() for selector in
                     (self.maskSelector, self.imageSelector, self.secondSelector))

    def _updateButtons(self, *_args):
        self.applyButton.enabled = self.maskSelector.currentNode() is not None
        self.editButton.enabled = self.logic.shown is not None and self.inputs == self._selection()
        self.exportButton.enabled = editing.is_copy(self.maskSelector.currentNode())
        for widget in (self.treeBox, self.branchBox, self.ostiumButton, self.saveButton):
            widget.enabled = bool(self.logic.trees) and self.logic.previewValid

    def onMaskChanged(self, node):
        # Switching to a real mask should never silently overlay synthetic data.
        if node not in self.demoNodes and not (node and node.GetNodeReference(editing.ORIGINAL) in self.demoNodes):
            for selector in (self.imageSelector, self.secondSelector):
                if selector.currentNode() in self.demoNodes:
                    selector.setCurrentNode(None)
        self._updateButtons()

    def onDemo(self):
        with slicer.util.tryWithErrorDisplay(_("Could not open the synthetic demo."), waitCursor=True):
            if len(self.demoNodes) != 3 or not all(slicer.mrmlScene.IsNodePresent(n) for n in self.demoNodes):
                self.demoNodes = self.logic.createDemo()
            self.show(*self.demoNodes)

    def _setCases(self, cases):
        self.cases = cases
        self.caseBox.clear()
        self.caseBox.addItems([str(number) for number in sorted(cases)])
        self.caseBox.enabled = self.caseButton.enabled = bool(cases)
        if 114 in cases:
            self.caseBox.setCurrentText("114")

    def onChooseFolder(self):
        folder = qt.QFileDialog.getExistingDirectory(
            slicer.util.mainWindow(), _("Select the parent of imagecas_extracted and imagecasx_extracted"))
        if not folder:
            return
        cases = imagecasx_cases(folder)
        if not cases:
            slicer.util.errorDisplay(_("No matching cases found. Select the folder containing both "
                                       "imagecas_extracted and imagecasx_extracted."))
            return
        self._setCases(cases)
        qt.QSettings().setValue("StraightenedVessel/Datasets", folder)

    def onOpenCase(self):
        with slicer.util.tryWithErrorDisplay(_("Could not open this ImageCAS-X case."), waitCursor=True):
            self.openCase(int(self.caseBox.currentText))

    def openCase(self, number, compare=None):
        if number not in self.cases:
            raise ValueError(f"No matching ImageCAS-X mask and ImageCAS CT for case {number}. "
                             "Choose a listed case or open your files under Inputs.")
        self.caseBox.setCurrentText(str(number))
        mask, image = self.cases[number]
        self.openFiles(mask, image, compare, reuse=True)

    def openFiles(self, mask, image=None, compare=None, reuse=False):
        self.show(load(mask, True, reuse), load(image, False, reuse) if image else None,
                  load(compare, True, reuse) if compare else None)

    def onOpen(self, selector, isMask):
        path = qt.QFileDialog.getOpenFileName(slicer.util.mainWindow(), _("Open"), "",
                                              _("Images (*.nii *.nii.gz *.nrrd *.mha)"))
        if path:
            with slicer.util.tryWithErrorDisplay(_("Could not open the file."), waitCursor=True):
                selector.setCurrentNode(load(path, isMask))

    def onApply(self):
        with slicer.util.tryWithErrorDisplay(_("Could not straighten this mask."), waitCursor=True):
            self.show(self.maskSelector.currentNode(), self.imageSelector.currentNode(),
                      self.secondSelector.currentNode())

    def show(self, mask, image=None, second=None):
        """Straighten the first tree's longest path, and fill in the lists."""
        for selector, node in ((self.maskSelector, mask), (self.imageSelector, image), (self.secondSelector, second)):
            selector.setCurrentNode(node)
        self.logic.setInputs(mask, image, second)
        self.inputs = (mask, image, second)
        self._listTrees(0)

    def _listTrees(self, tree, branch=0):
        """Fill both lists and show a path, defaulting to the longest one."""
        self.treeBox.clear()
        for item in self.logic.trees:
            count = len(item.branches)
            self.treeBox.addItem(f"{item.name} ({count} {'path' if count == 1 else 'paths'})")
        self.treeBox.setCurrentIndex(tree)
        self.onTree(tree, branch)
        self._updateButtons()

    def onTree(self, index, branch=0):
        tree = self.logic.trees[index]
        self.branchBox.clear()
        for i, path in enumerate(tree.branches):
            self.branchBox.addItem(f"to tip {i + 1}, {geometry.centerline(tree, path)[0][-1]:.0f} mm")
        self.branchBox.setCurrentIndex(branch)
        self.onBranch(branch)

    def onBranch(self, index):
        with slicer.util.tryWithErrorDisplay(_("Could not straighten this path."), waitCursor=True):
            self.logic.showPath(self.treeBox.currentIndex, index)
        self.status.text = self.logic.summary()

    def onPickOstium(self):
        """Let the user click one point, then start the nearest tree from there."""
        self._dropPicked()
        self.picked = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsFiducialNode", "Ostium")
        self.addObserver(self.picked, self.picked.PointPositionDefinedEvent, self.onOstiumPicked)
        slicer.modules.markups.logic().SetActiveList(self.picked)
        slicer.modules.markups.logic().StartPlaceMode(False)
        self.status.text = _("Click on the vessel in the 3D view, where it should start.")

    def onOstiumPicked(self, caller, event):
        point = [0.0] * 3
        self.picked.GetNthControlPointPositionWorld(0, point)
        # Removing a node inside its own event is not safe, so finish after it.
        qt.QTimer.singleShot(0, lambda: self.moveOstium(point))

    def moveOstium(self, point):
        self._dropPicked()
        with slicer.util.tryWithErrorDisplay(_("Could not start from there."), waitCursor=True):
            self._listTrees(self.logic.setOstium(point))

    def _dropPicked(self):
        if self.picked is not None:
            self.removeObserver(self.picked, self.picked.PointPositionDefinedEvent, self.onOstiumPicked)
            slicer.mrmlScene.RemoveNode(self.picked)
            self.picked = None

    def onEdit(self):
        with slicer.util.tryWithErrorDisplay(_("Could not open Segment Editor."), waitCursor=True):
            mask, image, second = self.inputs
            if any(n and n.GetParentTransformNode() for n in self.inputs):
                raise ValueError("Harden the input transforms in Slicer before editing.")
            self._dropPicked()
            work = editing.working_copy(mask)
            source = image if image else self.logic.editBackground()
            offsets = {name: marker.GetTable().GetValue(0, 0).ToDouble()
                       for name, marker in self.logic.markers.items()}
            # Hide any original segmentation overlay while painting its independent copy.
            hidden = []
            for other in (work.GetNodeReference(editing.ORIGINAL), second):
                if other and other.IsA("vtkMRMLSegmentationNode") and other.GetDisplayVisibility():
                    hidden.append(other)
                    other.SetDisplayVisibility(False)
            self.editSession = work, offsets, hidden
            self.logic.removeObservers()
            try:
                self.logic._showLayout(EDIT_LAYOUT_ID, EDIT_LAYOUT)
                slicer.util.selectModule("SegmentEditor")
                panel = slicer.modules.SegmentEditorWidget
                if self.returnButton is None:
                    self.returnButton = qt.QPushButton(_("Return to Straightened Vessel"))
                    self.returnButton.connect("clicked()", lambda: slicer.util.selectModule("StraightenedVessel"))
                    panel.layout.insertWidget(0, self.returnButton)
                self.returnButton.show()
                editor = panel.editor
                editor.setSegmentationNode(work)
                editor.setSourceVolumeNode(source)
                if not editor.currentSegmentID() and work.GetSegmentation().GetNumberOfSegments():
                    editor.setCurrentSegmentID(work.GetSegmentation().GetNthSegmentID(0))
                work.SetDisplayVisibility(True)
                slicer.app.processEvents()
                self.logic.placeEditSlices(source, offsets)
            except Exception:
                self._endEdit()
                slicer.util.selectModule("StraightenedVessel")
                self.logic.showPath(*self.logic.shown)
                raise

    def _endEdit(self):
        if self.editSession is None:
            return
        work, _, hidden = self.editSession
        self.editSession = None
        if self.returnButton:
            self.returnButton.hide()
        if work.GetScene():
            work.SetDisplayVisibility(False)
        for node in hidden:
            if node.GetScene():
                node.SetDisplayVisibility(True)

    def enter(self):
        """Return button and Slicer's own module history both pass through here."""
        if self.editSession is None:
            return
        work, offsets, _hidden = self.editSession
        self._endEdit()
        if not work.GetScene():
            self.logic.showPath(*self.logic.shown)
            return
        self.maskSelector.setCurrentNode(work)
        self.inputs = self._selection()
        self.logic.previewValid = False
        self._updateButtons()
        with slicer.util.tryWithErrorDisplay(
                _("Could not retrace the edited mask. The copy is still available to edit or save."),
                waitCursor=True):
            logic = self.logic
            treeIndex, branch = logic.shown
            tree = logic.trees[treeIndex]
            start = tree.points[tree.root]
            tip = tree.points[tree.branches[branch][-1]]
            self.status.text = _("Preview out of date. Edit the mask or select another mask and click Straighten.")
            logic.setInputs(*self.inputs)
            # Tree order and branch lengths can change after painting.
            index = min(range(len(logic.trees)), key=lambda i: logic.trees[i].nearest(start)[0])
            tree = logic.trees[index]
            distance, voxel = tree.nearest(start)
            if distance <= geometry.MAX_GAP and voxel != tree.root:
                tree.set_root(voxel)
            branch = min(range(len(tree.branches)),
                         key=lambda i: np.linalg.norm(tree.points[tree.branches[i][-1]] - tip))
            self._listTrees(index, branch)
            for name, offset in offsets.items():
                logic._sliceWidget(name).mrmlSliceNode().SetSliceOffset(min(offset, logic.line[0][-1]))

    def onExport(self):
        node = self.maskSelector.currentNode()
        path = qt.QFileDialog.getSaveFileName(
            slicer.util.mainWindow(), _("Save edited mask"), node.GetName() + ".nii.gz",
            _("Vessel mask (*.nii.gz *.nii *.seg.nrrd)"))
        if path:
            with slicer.util.tryWithErrorDisplay(_("Could not save the edited mask."), waitCursor=True):
                if not Path(path).suffix:
                    path += ".nii.gz"
                editing.save_copy(node, path)
                self.status.text = _("Saved edited mask to ") + path

    def onSave(self):
        path = qt.QFileDialog.getSaveFileName(slicer.util.mainWindow(), _("Save the view"),
                                              "straightened.png", _("Images (*.png)"))
        if path:
            with slicer.util.tryWithErrorDisplay(_("Could not save the image.")):
                self.logic.saveImage(path if os.path.splitext(path)[1] else path + ".png")


def load(path, isMask, reuse=False):
    """Load masks as label maps. Reopening a case can reuse its volumes in this scene."""
    path = os.path.abspath(path)
    if isMask and path.lower().endswith(".seg.nrrd"):
        return slicer.util.loadSegmentation(path, {"show": False})
    if reuse:
        kind = "vtkMRMLLabelMapVolumeNode" if isMask else "vtkMRMLScalarVolumeNode"
        for node in slicer.util.getNodesByClass(kind):
            storage = node.GetStorageNode()
            if node.GetClassName() == kind and storage and storage.GetFileName() == path:
                return node
    # Slicer would cut the name at the first dot, and 945.label.nii.gz and 945.img.nii.gz would both be 945.
    name = os.path.basename(path).removesuffix(".gz").rpartition(".")[0]
    reader = slicer.util.loadLabelVolume if isMask else slicer.util.loadVolume
    return reader(path, {"name": name, "show": False})


class StraightenedVesselLogic(ScriptedLoadableModuleLogic, VTKObservationMixin):
    """Holds the trees of one mask, and the nodes that show one path of them.

    The straightened vessel has coordinates of its own: x is the distance from the ostium, and y and z
    run across the vessel, with the centerline at 0, all in mm. The A to D views are slices of constant
    x, and the long view is the slice z = 0.
    """

    def __init__(self):
        ScriptedLoadableModuleLogic.__init__(self)
        VTKObservationMixin.__init__(self)
        self.forget()

    def forget(self):
        """Drop everything that belonged to the mask. Its nodes are already gone."""
        self.removeObservers()
        self.trees, self.volumes = [], {}  # volumes: name -> (array (i, j, k), affine)
        self.caseNodes, self.pathNodes = [], []
        self.shown = None  # (tree, path) on display
        self.previewValid = False
        self.frame = True  # whether the 3D camera still has to be pointed at the mask
        self.line = None  # (distance, points, u, v) of its centerline
        self.profiles = {}  # name -> radius (mm) at each distance

    def close(self):
        """Remove the nodes this module made."""
        self.removeObservers()
        self._remove(self.pathNodes)
        self._remove(self.caseNodes)

    # Inputs

    def createDemo(self):
        """Create ordinary input nodes without clearing or modifying the user's data."""
        mask, image, comparison, spacing = demo.volumes()
        affine = np.diag([spacing, spacing, spacing, 1.0])
        nodes = []
        self._volume("vtkMRMLLabelMapVolumeNode", "Demo mask", mask, affine, nodes)
        self._volume("vtkMRMLScalarVolumeNode", "Demo image", image, affine, nodes)
        self._volume("vtkMRMLLabelMapVolumeNode", "Demo comparison", comparison, affine, nodes)
        return nodes

    def setInputs(self, mask, image=None, second=None):
        """Read the nodes and find the trees of the mask, which takes a few seconds."""
        if mask is None:
            raise ValueError("Choose a mask first.")
        if image is not None and image in (mask, second):
            raise ValueError("Choose a vessel segmentation for each mask. Put the CT only in the CT field.")
        volumes = {"mask": self._read(mask, isMask=True)}
        if image is not None:
            volumes["image"] = self._read(image, isMask=False)
        if second is not None:
            volumes["second"] = self._read(second, isMask=True)
        trees = geometry.find_trees(*volumes["mask"])
        if not trees:
            raise ValueError(f"{mask.GetName()} holds no vessel longer than {geometry.MIN_TREE:.0f} mm.")
        self.close()
        self.forget()
        self.volumes, self.trees = volumes, trees
        self.names = {"mask": mask.GetName(), "second": second.GetName() if second is not None else None}
        self._showMask(mask)

    @staticmethod
    def _read(node, isMask):
        """A volume or segmentation node as (array (i, j, k), affine to RAS mm)."""
        temporary = None
        if node.IsA("vtkMRMLSegmentationNode"):
            temporary = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode")
            slicer.modules.segmentations.logic().ExportAllSegmentsToLabelmapNode(
                node, temporary, slicer.vtkSegmentation.EXTENT_REFERENCE_GEOMETRY)
            node = temporary
        try:
            if node.GetImageData() is None:
                raise ValueError(f"{node.GetName()} is empty.")
            array = slicer.util.arrayFromVolume(node)
            if array.ndim != 3:
                raise ValueError(f"{node.GetName()} is not a single 3D volume.")
            matrix = vtk.vtkMatrix4x4()
            node.GetIJKToRASMatrix(matrix)
            array = array > 0 if isMask else array
            return array.transpose(2, 1, 0), slicer.util.arrayFromVTKMatrix(matrix)
        finally:
            if temporary is not None:
                slicer.mrmlScene.RemoveNode(temporary)

    def setOstium(self, point) -> int:
        """Start the tree nearest to a RAS point from there, and return its index."""
        nearest = [tree.nearest(point) for tree in self.trees]
        index = int(np.argmin([distance for distance, _voxel in nearest]))
        self.trees[index].set_root(nearest[index][1])
        return index

    # Display

    def showPath(self, treeIndex, pathIndex):
        """Straighten one path of one tree, and show it."""
        tree = self.trees[treeIndex]
        s, points, radius = geometry.centerline(tree, tree.branches[pathIndex])
        if len(s) < 3:
            raise ValueError("This path is too short to straighten.")
        _tangent, u, v = geometry.planes_along(points)
        straight = {name: geometry.straighten(volume, affine, points, order=int(name == "image"),
                                              outside=-1024 if name == "image" else 0)
                    for name, (volume, affine) in self.volumes.items()}
        self.removeObservers()
        self._remove(self.pathNodes)
        self.shown, self.line = (treeIndex, pathIndex), (s, points, u, v)
        self.profiles = {name: geometry.equivalent_radius(straight[name])
                         for name in ("mask", "second") if name in straight}
        self.profiles["centerline"] = radius

        self._showLayout()
        background = self._showStraightened(straight)
        self._showTube(s, radius)
        self._showLine(points)
        self._showProfile()
        self._placeSlices(background)
        if self.frame:
            self._frameTree()
        self.previewValid = True

    def summary(self) -> str:
        """What is shown, and what the reader should know about how it was found."""
        tree = self.trees[self.shown[0]]
        lines = [f"{self.names['mask']} · {tree.name}, {self.line[0][-1]:.0f} mm from the estimated start "
                 "(ostium) to the tip.\n\nScroll inside A, B, C or D to move its marker along the vessel."]
        if tree.bridged:
            lines.append(f"{tree.bridged} breaks of up to {geometry.MAX_GAP:.0f} mm in this tree were bridged. "
                         "The mask's radius is 0 there.")
        if len(self.trees) == 1:
            lines.append("Only one vessel was found, not a left and a right tree.")
        elif len(self.trees) > 2:
            lines.append(f"{len(self.trees) - 2} more pieces lie more than {geometry.MAX_GAP:.0f} mm from both "
                         "trees, and are listed on their own.")
        return "\n\n".join(lines)

    def saveImage(self, path):
        import ScreenCapture

        ScreenCapture.ScreenCaptureLogic().captureImageFromView(None, path)

    @staticmethod
    def _remove(nodes):
        for node in nodes:
            if slicer.mrmlScene.IsNodePresent(node):
                slicer.mrmlScene.RemoveNode(node)
        nodes.clear()

    @staticmethod
    def _add(nodes, className, name):
        node = slicer.mrmlScene.AddNewNodeByClass(className, name)
        nodes.append(node)
        return node

    @staticmethod
    def _sliceWidget(name):
        return slicer.app.layoutManager().sliceWidget(f"Straight{name}")

    def _showMask(self, mask):
        """The mask's surface in the 3D view, in its place in the body."""
        volume, affine = self.volumes["mask"]
        low = np.array([np.flatnonzero(volume.any(axis=axes))[[0, -1]] for axes in ((1, 2), (0, 2), (0, 1))])
        box = tuple(slice(max(a - 1, 0), b + 2) for a, b in low)
        corner = affine.copy()
        corner[:3, 3] += affine[:3, :3] @ [s.start for s in box]
        reference = self._volume("vtkMRMLLabelMapVolumeNode", "mask", volume[box].astype(np.uint8), corner, [])
        segmentation = self._segmentation(self.caseNodes, f"{mask.GetName()} (vessels)", reference,
                                          {"mask": volume[box]})
        slicer.mrmlScene.RemoveNode(reference)
        segmentation.CreateClosedSurfaceRepresentation()
        display = segmentation.GetDisplayNode()
        display.SetOpacity3D(0.35)
        display.SetVisibility2D(False)
        ends = np.array([corner[:3, :3] @ index + corner[:3, 3] for index in ((0, 0, 0), volume[box].shape)])
        self.center, self.size = ends.mean(axis=0), float(np.linalg.norm(np.ptp(ends, axis=0)))

    def _volume(self, className, name, array, affine, nodes):
        """A volume node from an (i, j, k) array."""
        node = self._add(nodes, className, name)
        node.SetIJKToRASMatrix(slicer.util.vtkMatrixFromArray(affine))
        slicer.util.updateVolumeFromArray(node, np.ascontiguousarray(array.transpose(2, 1, 0)))
        node.CreateDefaultDisplayNodes()
        return node

    def _segmentation(self, nodes, name, reference, masks):
        node = self._add(nodes, "vtkMRMLSegmentationNode", name)
        node.SetHideFromEditors(True)  # disposable overlays must never become editing targets
        node.CreateDefaultDisplayNodes()
        node.SetReferenceImageGeometryParameterFromVolumeNode(reference)
        for key, mask in masks.items():
            segment = node.GetSegmentation().AddEmptySegment(
                key, self.names[key], _rgb(MASK_COLOR if key == "mask" else SECOND_COLOR))
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                np.ascontiguousarray(mask.transpose(2, 1, 0)).astype(np.uint8), node, segment, reference)
        return node

    def _showLayout(self, layoutID=LAYOUT_ID, layout=LAYOUT):
        manager = slicer.app.layoutManager()
        node = manager.layoutLogic().GetLayoutNode()
        if not node.IsLayoutDescription(layoutID):
            node.AddLayoutDescription(layoutID, layout)
        manager.setLayout(layoutID)
        slicer.app.processEvents()  # the views get their size, which _placeSlices needs

    def _showStraightened(self, straight):
        """The straightened image with the outlines of the masks. Returns the volume drawn behind."""
        affine = np.diag([geometry.STEP, geometry.PIXEL, geometry.PIXEL, 1.0])
        affine[1:3, 3] = -geometry.HALF_WIDTH
        masks = {name: straight[name] for name in ("mask", "second") if name in straight}
        if "image" in straight:
            array, window = straight["image"], IMAGE_WINDOW
        else:
            array, window = masks["mask"].astype(np.uint8), (0, 4)  # the mask itself, in dark gray
        background = self._volume("vtkMRMLScalarVolumeNode", "Straightened", array, affine, self.pathNodes)
        display = background.GetDisplayNode()
        display.SetAutoWindowLevel(False)
        display.SetWindowLevelMinMax(*window)
        outlines = self._segmentation(self.pathNodes, "Straightened masks", background, masks)
        display = outlines.GetDisplayNode()
        display.SetVisibility3D(False)
        display.SetVisibility2DFill(False)
        display.SetSliceIntersectionThickness(2)
        self._onlyIn(display, ["Long", *SECTIONS])
        return background

    def _onlyIn(self, display, names):
        for name in names:
            display.AddViewNodeID(self._sliceWidget(name).mrmlSliceNode().GetID())

    def _model(self, name, polydata, color, nodes=None):
        node = self._add(self.pathNodes if nodes is None else nodes, "vtkMRMLModelNode", name)
        node.SetAndObservePolyData(polydata)
        node.CreateDefaultDisplayNodes()
        display = node.GetDisplayNode()
        display.SetColor(_rgb(color))
        display.SetScalarVisibility(False)
        return node

    def _showTube(self, s, radius):
        """A tube of the centerline's radius around the straightened vessel. Its cuts are the +-r lines
        of the long view and the circles of the cross-sections."""
        line = _polyline(np.c_[s, np.zeros((len(s), 2))])
        values = vtk.vtkDoubleArray()
        values.SetName("radius")
        for value in radius:
            values.InsertNextValue(value)
        line.GetPointData().SetScalars(values)
        tube = vtk.vtkTubeFilter()
        tube.SetInputData(line)
        tube.SetNumberOfSides(48)
        tube.SetVaryRadiusToVaryRadiusByAbsoluteScalar()
        tube.Update()
        display = self._model("Centerline radius", tube.GetOutput(), RADIUS_COLOR).GetDisplayNode()
        display.SetVisibility3D(False)
        display.SetVisibility2D(True)
        display.SetSliceIntersectionThickness(2)
        self._onlyIn(display, ["Long", *SECTIONS])

    def _showLine(self, points):
        """The path in the 3D view, its ostium, and a ring at each cross-section."""
        self._model("Path", _tube(points, 0.5), RADIUS_COLOR)
        ball = vtk.vtkSphereSource()
        ball.SetCenter(points[0])
        ball.SetRadius(1.8)
        ball.Update()
        self._model("Ostium", ball.GetOutput(), RADIUS_COLOR)
        self.rings = {name: self._model(f"Cross-section {name}", vtk.vtkPolyData(), color)
                      for name, (color, _start) in SECTIONS.items()}
        # And its line in the long view, the cut of a plane across the straightened vessel.
        self.cuts = {name: self._model(f"Cross-section {name} line", vtk.vtkPolyData(), color)
                     for name, (color, _start) in SECTIONS.items()}
        for node in self.cuts.values():
            node.GetDisplayNode().SetVisibility3D(False)
            node.GetDisplayNode().SetVisibility2D(True)
            node.GetDisplayNode().SetSliceIntersectionThickness(2)
            self._onlyIn(node.GetDisplayNode(), ["Long"])

    def _frameTree(self):
        """Look at the whole mask from the front, on black. Done once per mask: the user may turn it."""
        manager = slicer.app.layoutManager()
        for i in range(manager.threeDViewCount):
            view = manager.threeDWidget(i).mrmlViewNode()
            if view.GetSingletonTag() == "Straight3D":
                view.SetBackgroundColor(0, 0, 0)
                view.SetBackgroundColor2(0, 0, 0)
                view.SetBoxVisible(False)
                view.SetAxisLabelsVisible(False)
                camera = slicer.modules.cameras.logic().GetViewActiveCameraNode(view)
                camera.SetFocalPoint(self.center)
                camera.SetPosition(self.center + [0, 1.7 * self.size, 0])  # anterior is +y
                camera.SetViewUp(0, 0, 1)
                camera.ResetClippingRange()
        self.frame = False

    def _showProfile(self):
        """The radius along the vessel, with a vertical line at each cross-section."""
        s = self.line[0]
        self.top = float(np.ceil(2.2 * max(r.max() for r in self.profiles.values())) / 2)
        chart = self._add(self.pathNodes, "vtkMRMLPlotChartNode", "Radius along the vessel")
        table = self._table("Radius", {"distance (mm)": s, **self.profiles})
        labels = {"mask": (f"{self.names['mask']}: from its area", MASK_COLOR),
                  "second": (f"{self.names['second']}: from its area", SECOND_COLOR),
                  "centerline": (f"{self.names['mask']}: centerline to boundary", RADIUS_COLOR)}
        for name in self.profiles:
            label, color = labels[name]
            self._series(chart, table, label, "distance (mm)", name, color, dash=name == "centerline")
        self.markers = {}
        for name, (color, _start) in SECTIONS.items():
            self.markers[name] = self._table(f"Cross-section {name} position", {"x": [0, 0], "y": [0, self.top]})
            self._series(chart, self.markers[name], name, "x", "y", color)
        chart.SetTitleVisibility(False)
        chart.SetLegendFontSize(11)
        chart.SetAxisTitleFontSize(13)
        chart.SetXAxisTitle("distance from the ostium (mm)")
        chart.SetYAxisTitle("radius (mm)")
        chart.SetXAxisRangeAuto(False)
        chart.SetXAxisRange(0, float(s[-1]))
        chart.SetYAxisRangeAuto(False)
        chart.SetYAxisRange(0, self.top)
        manager = slicer.app.layoutManager()
        for i in range(manager.plotViewCount):
            view = manager.plotWidget(i).mrmlPlotViewNode()
            if view.GetSingletonTag() == "StraightRadius":
                view.SetPlotChartNodeID(chart.GetID())

    def _table(self, name, columns):
        table = self._add(self.pathNodes, "vtkMRMLTableNode", name)
        slicer.util.updateTableFromArray(table, [np.asarray(c, float) for c in columns.values()], list(columns))
        return table

    def _series(self, chart, table, name, x, y, color, dash=False):
        series = self._add(self.pathNodes, "vtkMRMLPlotSeriesNode", name)
        series.SetAndObserveTableNodeID(table.GetID())
        series.SetXColumnName(x)
        series.SetYColumnName(y)
        series.SetPlotType(series.PlotTypeScatter)
        series.SetMarkerStyle(series.MarkerStyleNone)
        series.SetLineStyle(series.LineStyleDash if dash else series.LineStyleSolid)
        series.SetLineWidth(2)
        series.SetColor(_rgb(color))
        chart.AddAndObservePlotSeriesNodeID(series.GetID())

    def editBackground(self):
        """Segment Editor needs a scalar source. Discard this snapshot when we refresh."""
        mask, affine = self.volumes["mask"]
        source = self._volume("vtkMRMLScalarVolumeNode", "Mask before editing",
                              mask.astype(np.uint8), affine, self.caseNodes)
        source.GetDisplayNode().SetAutoWindowLevel(False)
        source.GetDisplayNode().SetWindowLevelMinMax(0, 4)
        return source

    def placeEditSlices(self, source, offsets):
        """Show the same cross-sections as A–D, this time in the original RAS coordinate system."""
        _, points, u, v = self.line
        for name, offset in offsets.items():
            widget = self._sliceWidget("Edit" + name)
            composite = widget.mrmlSliceCompositeNode()
            composite.SetBackgroundVolumeID(source.GetID())
            composite.SetForegroundVolumeID(None)
            composite.SetLabelVolumeID(None)
            i = int(np.rint(offset / geometry.STEP))  # same plane as the 3D ring in _follow
            matrix = np.eye(4)
            matrix[:3, :3] = np.column_stack((u[i], v[i], np.cross(u[i], v[i])))
            matrix[:3, 3] = points[i]
            node = widget.mrmlSliceNode()
            node.GetSliceToRAS().DeepCopy(slicer.util.vtkMatrixFromArray(matrix))
            node.UpdateMatrices()
            width, height = node.GetDimensions()[:2]
            scale = 2 * geometry.HALF_WIDTH / max(1, min(width, height))
            node.SetFieldOfView(scale * width, scale * height, min(source.GetSpacing()))
            node.SetXYZOrigin(0, 0, 0)

    def _placeSlices(self, background):
        """Point the slice views at the straightened vessel, and follow the cross-sections."""
        self.sizes = {}  # view name -> its size in pixels, to notice when it changes
        length = float(self.line[0][-1])
        for name in ("Long", *SECTIONS):
            widget = self._sliceWidget(name)
            composite = widget.mrmlSliceCompositeNode()
            composite.SetBackgroundVolumeID(background.GetID())
            composite.SetForegroundVolumeID(None)
            composite.SetLabelVolumeID(None)
            node = widget.mrmlSliceNode()
            if name == "Long":
                axes, at = np.eye(3), [length / 2, 0, 0]
            else:  # y to the right and z up, looking along x
                axes, at = np.eye(3)[:, [1, 2, 0]], [SECTIONS[name][1] * length, 0, 0]
            matrix = np.eye(4)
            matrix[:3, :3], matrix[:3, 3] = axes, at
            node.GetSliceToRAS().DeepCopy(slicer.util.vtkMatrixFromArray(matrix))
            node.UpdateMatrices()
            self._fit(name)
            self.addObserver(node, vtk.vtkCommand.ModifiedEvent, self._onSliceChanged)
            if name != "Long":
                self._follow(name)

    def _onSliceChanged(self, node, event):
        name = node.GetSingletonTag().removeprefix("Straight")
        if self.sizes[name] != node.GetDimensions()[:2]:
            self.sizes[name] = node.GetDimensions()[:2]
            # Slicer zooms the view right after this event, so fit it after that.
            qt.QTimer.singleShot(0, lambda: self.line is not None and self._fit(name))
        if name != "Long":
            self._follow(name)

    def _fit(self, name):
        """Fit a slice view to the straightened vessel."""
        if slicer.app.layoutManager().layout != LAYOUT_ID:
            return
        node = self._sliceWidget(name).mrmlSliceNode()
        width, height = size = node.GetDimensions()[:2]
        self.sizes[name] = size
        if min(size) < 1:
            return
        across = 2 * geometry.HALF_WIDTH
        if name == "Long":  # fills the view both ways, so it is stretched across the vessel
            view = [1.02 * float(self.line[0][-1]), across]
        else:
            view = [across * width / min(size), across * height / min(size)]
        node.SetFieldOfView(*view, geometry.STEP)
        node.SetXYZOrigin(0, 0, 0)

    def _follow(self, name):
        """Move a cross-section's ring in 3D and its lines in the long view and the plot to its view."""
        # Slicer reads x as the patient's right; here it is the distance from the ostium.
        self._sliceWidget(name).sliceController().sliceOffsetSlider().prefix = ""
        s, points, u, v = self.line
        at = float(np.clip(self._sliceWidget(name).mrmlSliceNode().GetSliceOffset(), 0, s[-1]))
        table = self.markers[name].GetTable()
        if table.GetValue(0, 0).ToDouble() == at and self.rings[name].GetPolyData().GetNumberOfPoints():
            return
        i = int(np.rint(at / geometry.STEP))
        angle = np.linspace(0, 2 * np.pi, 49)[:, None]
        self.rings[name].SetAndObservePolyData(
            _tube(points[i] + 4 * (np.cos(angle) * u[i] + np.sin(angle) * v[i]), 0.35))
        plane, wide = vtk.vtkPlaneSource(), 2 * geometry.HALF_WIDTH
        plane.SetOrigin(at, -wide, -wide)
        plane.SetPoint1(at, wide, -wide)
        plane.SetPoint2(at, -wide, wide)
        plane.Update()
        self.cuts[name].SetAndObservePolyData(plane.GetOutput())
        for row in (0, 1):
            table.SetValue(row, 0, vtk.vtkVariant(at))
        table.Modified()
        self.markers[name].Modified()  # what the plot listens to


class StraightenedVesselTest(ScriptedLoadableModuleTest):
    """Two synthetic vessels of known length and radius, placed like coronary arteries."""

    def runTest(self):
        slicer.mrmlScene.Clear()
        spacing = 0.5
        ijk = np.stack(np.meshgrid(*(np.arange(n) * spacing for n in (80, 100, 160)), indexing="ij"), -1)
        mask = np.zeros(ijk.shape[:3], np.uint8)
        # Straight down from (10, 10, 70) and (22, 35, 54): 60 and 45 mm, tapering from 2.5 to 1.5 mm.
        for x, y, top, length in ((10, 10, 70, 60), (22, 35, 54, 45)):
            along = top - ijk[..., 2]
            radius = 2.5 - along / length
            across = np.hypot(ijk[..., 0] - x, ijk[..., 1] - y)
            mask[(along >= 0) & (along <= length) & (across <= radius)] = 1
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", "synthetic")
        node.SetSpacing(spacing, spacing, spacing)
        slicer.util.updateVolumeFromArray(node, mask.transpose(2, 1, 0))

        slicer.util.selectModule("StraightenedVessel")
        widget = slicer.modules.StraightenedVesselWidget
        self.assertIsNone(widget.maskSelector.currentNode())
        self.assertFalse(widget.applyButton.enabled)
        widget.show(node)
        logic = widget.logic
        with self.assertRaisesRegex(ValueError, "only in the CT field"):
            logic.setInputs(node, image=node)
        with self.assertRaisesRegex(ValueError, "No matching ImageCAS-X"):
            widget.openCase(-1)
        self.assertEqual([tree.name for tree in logic.trees], ["left", "right"])
        for tree, start, length in zip(logic.trees, ((10, 10, 70), (22, 35, 54)), (60, 45)):
            self.assertLess(tree.nearest(start)[0], 1)
            self.assertLess(np.linalg.norm(tree.points[tree.root] - start), 4)
            self.assertAlmostEqual(geometry.centerline(tree, tree.branches[0])[0][-1], length, delta=3)
        s = logic.line[0]
        middle = (s > 5) & (s < 55)
        error = logic.profiles["mask"][middle] - (2.5 - s[middle] / 60)
        self.assertLess(np.abs(error).max(), 0.25)

        slicer.app.layoutManager().sliceWidget("StraightB").mrmlSliceNode().SetSliceOffset(30)
        self.assertEqual(logic.markers["B"].GetTable().GetValue(0, 0).ToDouble(), 30)
        widget.moveOstium([10, 10, 10])  # the tip of the left one
        self.assertLess(np.linalg.norm(logic.trees[0].points[logic.trees[0].root] - [10, 10, 10]), 2)
        widget.demoButton.click()
        self.assertEqual([len(tree.branches) for tree in logic.trees], [2, 1])
        self.assertEqual(logic.shown, (0, 0))
        self.assertAlmostEqual(logic.line[0][-1], 98.5, delta=2)
        c = round(len(logic.line[0]) * SECTIONS["C"][1])
        self.assertGreater(logic.profiles["mask"][c] - logic.profiles["second"][c], 0.4)
        self._testEdit(widget)
        widget.maskSelector.setCurrentNode(node)
        self.assertIsNone(widget.imageSelector.currentNode())
        self.assertIsNone(widget.secondSelector.currentNode())
        self.delayDisplay("Test passed")

    def _testEdit(self, widget):
        """Exercise both brushes, undo, the refreshed preview and the exported label map."""
        import tempfile

        mask, image, comparison = widget.demoNodes
        original = slicer.util.arrayFromVolume(mask).copy()
        logic = widget.logic
        logic._sliceWidget("B").mrmlSliceNode().SetSliceOffset(35)
        center = logic.line[1][round(35 / geometry.STEP)]
        widget.onEdit()
        editor = slicer.modules.SegmentEditorWidget.editor
        work = editor.segmentationNode()
        self.assertTrue(editing.is_copy(work))
        self.assertEqual(editor.sourceVolumeNode(), image)
        view = logic._sliceWidget("EditB")
        matrix = slicer.util.arrayFromVTKMatrix(view.mrmlSliceNode().GetSliceToRAS())
        np.testing.assert_allclose(matrix[:3, 3], center)
        interactor = view.sliceView().interactor()

        def stroke(effect, start, end):
            editor.setActiveEffectByName(effect)
            slicer.app.processEvents()
            width, height = interactor.GetSize()
            pixels = min(width, height) / (2 * geometry.HALF_WIDTH)
            for event, distance in (("MouseMoveEvent", start), ("LeftButtonPressEvent", start),
                                    ("MouseMoveEvent", end), ("LeftButtonReleaseEvent", end)):
                interactor.SetEventInformation(width // 2 + round(distance * pixels), height // 2, 0, 0)
                interactor.InvokeEvent(event)
                slicer.app.processEvents()
            return logic._read(work, True)[0].T

        self.assertLess(stroke("Erase", 0, 0).sum(), original.sum())
        editor.undo()
        np.testing.assert_array_equal(logic._read(work, True)[0].T, original)
        edited = stroke("Paint", 1.7, 2.7)
        self.assertGreater(edited.sum(), original.sum())
        self.assertTrue(np.all(edited >= original))
        widget.returnButton.click()
        self.assertEqual(widget._selection(), (work, image, comparison))
        self.assertTrue(widget.exportButton.enabled)
        self.assertAlmostEqual(logic._sliceWidget("B").mrmlSliceNode().GetSliceOffset(), 35)
        np.testing.assert_array_equal(logic.volumes["mask"][0].T, edited)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(mask), original)
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "edited.nii.gz")
            editing.save_copy(work, path)
            saved = load(path, True)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(saved), edited)
            slicer.mrmlScene.RemoveNode(saved)

            # Imported vessel labels are often sparse. An unchanged round trip must keep them.
            labels = original.copy() * 2
            labels[:len(labels) // 2] *= 6
            nodes = []
            sparse = logic._volume("vtkMRMLLabelMapVolumeNode", "Sparse labels", labels.T,
                                   logic.volumes["mask"][1], nodes)
            copy = editing.working_copy(sparse)
            path = str(Path(folder) / "labels.nii.gz")
            editing.save_copy(copy, path)
            saved = load(path, True)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(saved), labels)
            logic._remove([saved, copy, *nodes])
        widget.onEdit()
        self.assertEqual(editor.segmentationNode(), work)
        slicer.util.selectModule("StraightenedVessel")


def _polyline(points):
    vertices, cells = vtk.vtkPoints(), vtk.vtkCellArray()
    cells.InsertNextCell(len(points))
    for point in points:
        cells.InsertCellPoint(vertices.InsertNextPoint(point))
    line = vtk.vtkPolyData()
    line.SetPoints(vertices)
    line.SetLines(cells)
    return line


def _tube(points, radius):
    tube = vtk.vtkTubeFilter()
    tube.SetInputData(_polyline(points))
    tube.SetNumberOfSides(12)
    tube.SetRadius(radius)
    tube.Update()
    return tube.GetOutput()
