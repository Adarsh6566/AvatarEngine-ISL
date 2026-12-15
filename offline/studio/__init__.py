"""Sign Training Studio: collect clips, process them to canonical motion, stage them.

Three things are kept deliberately apart, in code and in every record written:

  COLLECTING   a video is checked and stored with its metadata.
  PROCESSING   motion is extracted, screened and, when enough takes pass, built
               into a canonical source_skeleton.v1 stream.
  TRAINING     NOT done here. Nothing in this package trains or updates a model;
               every record says so (`training.performed: false`).
"""
