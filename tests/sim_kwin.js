const fs = require("fs");
function Sig(){ const h=[]; return {connect:f=>h.push(f), emit:(...a)=>h.forEach(f=>f(...a))}; }
const D1={id:"d1",name:"Desktop 1"}, D2={id:"d2",name:"Desktop 2"};
function W(pid, desktops, opts={}) { return Object.assign({pid, desktops, onAllDesktops:false, normalWindow:true, dialog:false, resourceClass:"floorp", caption:"t"+pid, desktopsChanged:Sig()}, opts); }
const wins=[W(10,[D1]), W(20,[D2]), W(30,[],{onAllDesktops:true}), W(40,[D2],{normalWindow:false}), W(0,[D1]), W(60,[D1,D2])];
const calls=[];
global.workspace={currentDesktop:D1, windowList:()=>wins, windowAdded:Sig(), windowRemoved:Sig(), currentDesktopChanged:Sig()};
global.callDBus=(...a)=>calls.push(a);
const shortcuts={}; global.registerShortcut=(n,t,k,f)=>{shortcuts[k]=f;};
eval(fs.readFileSync("kwin/contents/code/main.js","utf8"));
console.log("initial:", calls.at(-1)[4]);
workspace.currentDesktop=D2; workspace.currentDesktopChanged.emit(D1);
console.log("switch:", calls.at(-1)[4]);
workspace.activeWindow=wins[1]; shortcuts["Meta+K"]();
console.log("Meta+K:", calls.at(-1).slice(3).join(" "));
