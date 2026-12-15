const assert=require("node:assert/strict");
const {rankDaily}=require("./trinity_v2_free_quotes.js");
assert.deepEqual(rankDaily([1.0,2.2,-0.5]),[1,0,2]);
assert.deepEqual(rankDaily([undefined,-2,-1]),[2,1,0]);
assert.deepEqual(rankDaily([0,0,NaN]),[0,1,2]);
assert.deepEqual(rankDaily([null,undefined,NaN]),[0,1,2]);
assert.deepEqual(rankDaily([-1,-3,-2]),[0,2,1]);
assert.deepEqual(rankDaily([]),[]);
console.log("PASS: mobile ranking, missing quotes, negatives and stable ties");
