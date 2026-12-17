"""Open Straightened Vessel in Slicer, optionally with a local case or a custom mask.

    Slicer --python-script straighten.py --case 114
    Slicer --python-script straighten.py mask.nii.gz [--image ct.nii.gz] [--compare other.nii.gz]
"""

import argparse

import slicer

parser = argparse.ArgumentParser(prog="straighten.py")
source = parser.add_mutually_exclusive_group()
source.add_argument("mask", nargs="?", help="vessel mask, any label above 0 counts")
source.add_argument("--case", type=int, help="local ImageCAS-X case number, including the matching CT")
parser.add_argument("--image", help="the CT to draw behind it")
parser.add_argument("--compare", help="a second mask, sampled along the first one's vessel")
args = parser.parse_args()

with slicer.util.tryWithErrorDisplay("Could not open Straightened Vessel.", waitCursor=True):
    slicer.util.selectModule("StraightenedVessel")
    widget = slicer.modules.StraightenedVesselWidget
    if args.case is not None:
        if args.image:
            raise ValueError("--case includes the matching CT. Omit --image.")
        widget.openCase(args.case, args.compare)
    elif args.mask:
        widget.openFiles(args.mask, args.image, args.compare)
    elif args.image or args.compare:
        raise ValueError("Choose a vessel mask or specify --case with a case number.")
