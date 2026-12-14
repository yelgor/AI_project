// Assumptions for an illustrative, shared half-duplex bearer.
// These are not factory modes or measured sensitivities of any radio.
export const profiles=[
  {name:'9,6 кбіт/с · 25 Гц',rate:9600,bw:50000,hz:25,telemetry:1},
  {name:'57,6 кбіт/с · 50 Гц',rate:57600,bw:200000,hz:50,telemetry:5},
  {name:'250 кбіт/с · 100 Гц',rate:250000,bw:1000000,hz:100,telemetry:10},
];
export function budget({rate,bw,hz,telemetry},rssi,margin=10){
  const noise=-174+10*Math.log10(bw)+6;
  const sensitivity=noise+6;
  const threshold=sensitivity+margin;
  const available=rate*.8;
  const control=(16+10)*8*hz;
  const status=(32+10)*8*telemetry;
  const spare=available-control-status;
  const report=768*1024*8*(74/64);
  return {noise,sensitivity,threshold,available,control,status,spare,
    headroom:rssi==null?null:rssi-threshold,link:rssi!=null&&rssi>=threshold&&spare>=0,
    map:8192*8*(74/64)/5,seconds:spare>0?report/spare:Infinity,video:1e6*(74/64)};
}
