# Canonical dataset release: 2026-08-12

This release contains the frozen canonical data generation used by the validated strategy engine in this repository.

## Identity

- Generation ID: `20260812T115652.406683Z-cc4c723088b1`
- Archive: `india-nifty-momentum-dataset-20260812T115652.406683Z-cc4c723088b1.tar.zst`
- SHA-256: `591266df45d814b40ecd4cfcfc563d58620fca76a939fa956017f2296fa7695c`
- Generation-manifest SHA-256: `20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf`

## What it contains

- Canonical adjusted Indian-equity price panel
- Point-in-time liquidity universes and entity mappings
- Market calendars, index/reference series and sector-supporting assets
- Content hashes and provenance metadata needed to verify an installation

## Intended use

The release supports absolute-return Indian-equity research. Dividends are excluded. The reconstructed liquidity universes are research universes and are not interchangeable with official historical index membership.

Install and verify it with `python scripts/install_dataset.py` after cloning the repository.
