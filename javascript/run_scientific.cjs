// Local harness only; no fetch, no credentials.
const fs=require("node:fs"),path=require("node:path");
const {emiEvaluate}=require("./scientific.js");
const root=path.resolve(__dirname,"..");
const catalog=JSON.parse(fs.readFileSync(path.join(root,"contracts/scientific-metrics.json"),"utf8"));
const fixtures=JSON.parse(fs.readFileSync(path.join(root,"fixtures/scientific_cases.json"),"utf8"));
process.stdout.write(JSON.stringify(fixtures.map(c=>emiEvaluate(c.request,catalog))));
