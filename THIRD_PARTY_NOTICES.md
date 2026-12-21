# Third-party components

The SumRivet license applies only to original project material. Third-party components retain their own terms.

- [Frontend dependency lock](frontend/package-lock.json) identifies React, React DOM, Lucide React, Tailwind and build tooling. Inspect installed package license files and the generated frontend/dist/.vite/license.md after building.
- [Runtime](runtime.lock) and [development](requirements.lock) pins identify Python dependencies. Inspect the installed distributions' license files, including bundled native libraries in PDF and OCR wheels.
- [English OCR data](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) is fetched during setup under [Apache 2.0](https://github.com/tesseract-ocr/tessdata_fast/blob/4.1.0/LICENSE).
- CPython and Windows are supplied by the operator. The source release excludes installed runtimes, downloaded model weights, wheels and generated frontend bundles.

Review complete dependency and native-library notices before any separately authorized binary distribution.
