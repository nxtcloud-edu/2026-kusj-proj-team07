class ArcanaPCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block=new Int16Array(1024);
    this.offset=0;
  }
  process(inputs) {
    const mono=inputs[0]?.[0];
    if (mono) for (const sample of mono) {
      this.block[this.offset++]=Math.round(Math.max(-1,Math.min(1,sample))*32767);
      if(this.offset===this.block.length){
        this.port.postMessage(this.block.buffer,[this.block.buffer]);
        this.block=new Int16Array(1024);
        this.offset=0;
      }
    }
    return true;
  }
}
registerProcessor("arcana-pcm",ArcanaPCM);
