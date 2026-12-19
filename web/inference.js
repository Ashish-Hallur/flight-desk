import {Wllama} from './vendor/wllama.js';
let engine;
export async function prepare(){
  const model = await (await fetch('/model.gguf')).blob();
  if(model.size !== 491400032) throw Error('Model unavailable');
  engine = new Wllama({default:location.origin+'/vendor/wllama.wasm'});
  await engine.loadModel([model],{n_ctx:2048,n_gpu_layers:0,n_threads:Math.min(4,navigator.hardwareConcurrency||1)});
}
export async function infer({prompt,grammar}){
  const result=await engine.createChatCompletion({messages:[{role:'user',content:prompt}],max_tokens:150,temperature:0,grammar});
  return result.choices[0].message.content;
}
