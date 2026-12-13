export default async ({page}) => {
  await page.context().route('**/*', async route=>{
    const req=route.request()
    const url=new URL(req.url())
    if (req.resourceType()==='document' && !['GET','HEAD'].includes(req.method())) return route.abort()
    const method=req.method()
    const dangerous=/checkout|payment|purchase|place[-_]?order|add[-_]?to[-_]?cart|reserve[-_]?room|create[-_]?booking|login|password|register|subscribe/i
    if(url.protocol!=='https:' || dangerous.test(decodeURI(url.pathname+url.search)) ||
        !['GET','HEAD','OPTIONS','POST'].includes(method) ||
        (method==='POST' && (!/search|availab|timetable|journey|price|quote|calendar|suggest|graphql|connectionlist|autocomplete/i.test(url.pathname) ||
            /mutation|payment|checkout|placeorder|createbooking|addtocart|password/i.test(req.postData()||''))))
      return route.abort()
    return route.continue()
  })
}
