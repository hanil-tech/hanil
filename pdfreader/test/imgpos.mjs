//  저장한 PDF 의 첫 쪽 그림 자리 — node test/imgpos.mjs <pdf> → [[x,y,w,h],…] (PDF 좌표)
import fs from 'fs';
import { PDFDocument } from 'pdf-lib';
import { listImages } from '../src/content.js';
const doc = await PDFDocument.load(fs.readFileSync(process.argv[2]));
console.log(JSON.stringify(listImages(doc, doc.getPage(0)).map((im) => [im.m[4], im.m[5], im.m[0], im.m[3]].map((v) => Math.round(v)))));
