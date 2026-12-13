// Narrow stdio bridge. No credentials, JS evaluation, personal profile or persistent cookies.
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import { createInterface } from 'node:readline'
import { resolve } from 'node:path'
import { lookup } from 'node:dns/promises'
import http from 'node:http'
import net from 'node:net'
import { setTimeout as sleep } from 'node:timers/promises'

// Connect to the checked public IPv4 address, never re-resolve after checking.
const deny = new net.BlockList()
for (const subnet of ['0.0.0.0/8','10.0.0.0/8','100.64.0.0/10','127.0.0.0/8',
  '169.254.0.0/16','172.16.0.0/12','192.0.0.0/24','192.0.2.0/24','192.168.0.0/16',
  '198.18.0.0/15','198.51.100.0/24','203.0.113.0/24','224.0.0.0/3']) {
  const [addr,len] = subnet.split('/')
  deny.addSubnet(addr,Number(len))
}
const server=http.createServer((_,res)=>res.writeHead(403).end())
server.on('connect',async(req,client,head)=>{
  client.on('error',()=>client.destroy())
  try {
    const host=req.url.match(/^([a-z0-9.-]+\.[a-z]{2,}):443$/i)?.[1]
    if (!host) return client.destroy()
    const {address}=await lookup(host,{family:4})
    if (deny.check(address) || client.destroyed) return client.destroy()
    const upstream=net.connect(443,address,()=>{
      client.write('HTTP/1.1 200 Connection Established\r\n\r\n')
      if (head.length) upstream.write(head)
      upstream.pipe(client).pipe(upstream)
    })
    client.once('close',()=>upstream.destroy())
    upstream.on('error',()=>client.destroy())
    upstream.on('close',()=>client.destroy())
  } catch { client.destroy() }
})
await new Promise(r=>server.listen(0,'127.0.0.1',r))
const args=[resolve('node_modules/@playwright/mcp/cli.js'),'--headless','--isolated','--sandbox',
  '--proxy-server','http://127.0.0.1:'+server.address().port,'--proxy-bypass','<-loopback>',
  '--block-service-workers','--image-responses','omit','--snapshot-mode','none',
  '--timeout-navigation','22000','--output-dir',process.argv[2],'--init-page',resolve('guard.ts')]
if (process.argv[3]) args.push('--executable-path',process.argv[3])
else args.push('--browser','chromium')
const mcp=new Client({name:'live-research',version:'1'})
const call=async(name,params={})=>{
  const result=await mcp.callTool({name:'browser_'+name,arguments:params})
  const text=result.content.map(x=>x.text||'').join('\n')
  if(result.isError)throw new Error(text.slice(0,200))
  return text
}
const reply=o=>process.stdout.write(JSON.stringify(o)+'\n')
try {
  await mcp.connect(new StdioClientTransport({command:process.execPath,args}))
  reply({ready:true})
  for await (const line of createInterface({input:process.stdin})) {
    const {action,target,value}=JSON.parse(line)
    let error=''
    try {
      if(action==='open'){
        const navigation=await call('navigate',{url:value})
        if (/HTTP status: (401|403|429)|ERR_HTTP_RESPONSE_CODE_FAILURE/i.test(navigation))
          error='Access denied'
      }
      else if(action==='click') await call('click',{target})
      else if(action==='fill') await call('type',{target,text:value})
      else if(action==='select') await call('select_option',{target,values:[value]})
      else if(action==='tab') await call('tabs',{action:'select',index:Number(value)})
      else if(action!=='wait') throw new Error('Unsupported action')
    } catch (e) { error=e.message.split('\n').slice(0,2).join(' ').slice(0,150) }
    await sleep(action==='wait'?1900:1000)
    try { reply({error,text:await call('snapshot')}) }
    catch(e){reply({error:e.message.slice(0,250),text:''})}
  }
} finally { await mcp.close(); server.close(); process.exit() }
