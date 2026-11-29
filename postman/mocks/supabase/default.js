// Local contract-shaped fixtures; never proxy to a real provider.
const http = require('http');
const PROVIDER = "supabase";
const send = (res, status, data, headers={}) => { res.writeHead(status, {'Content-Type':'application/json', ...headers}); res.end(JSON.stringify(data)); };
http.createServer(async (req, res) => {
  const path = new URL(req.url, 'http://fixture.local').pathname;
  let raw=''; for await (const chunk of req) raw += chunk;
  let body=req.body || {}; try { body=raw ? JSON.parse(raw) : body; } catch { return send(res,400,{error:'bad_json'}); }
  const scenario=req.headers['x-fixture-case'];
  if (scenario==='unauthorized') return send(res,401,{message:'Bad credentials'});
  if (scenario==='rate-limit') return send(res,429,{message:'Too many requests'}, {'Retry-After':'1'});
  if (scenario==='redirect') return send(res,302,{message:'moved'}, {'Location':'https://example.invalid/token-leak'});
  if (scenario==='oversize') return send(res,200,{padding:'x'.repeat(2**21+1)});
  if (scenario==='html-error') { res.writeHead(502, {'Content-Type':'text/html'}); return res.end('<h1>Bad Gateway</h1>'); }
  const route = req.method+' '+path;
  if (PROVIDER==='github') {
    if(route==='GET /user') return send(res,200,{id:1, login:'fixture-user'});
    if(route==='GET /user/repos') return send(res,200,[{id:2, name:'fixture-repo', full_name:'fixture-user/fixture-repo', html_url:'https://github.com/fixture-user/fixture-repo'}]);
  }
  if(PROVIDER==='notion') {
    if(route==='GET /v1/users/me') return send(res,200,{object:'user',id:'fixture-bot',type:'bot',name:'Fixture Notion'});
    if(route==='POST /v1/search' && body.page_size===30 && body.filter?.value==='page') return send(res,200,{object:'list',results:[],has_more:false,next_cursor:null});
  }
  if(PROVIDER==='slack') {
    if(route==='POST /api/auth.test') return send(res,200,{ok:true,team_id:'T',team:'Fixture Slack',user_id:'U',user:'fixture-user'});
    if(route==='GET /api/conversations.list') return send(res,200,{ok:true,channels:[],response_metadata:{next_cursor:''}});
  }
  if(PROVIDER==='linear' && route==='POST /graphql' && typeof body.query==='string') {
    if(body.query.includes('assignedIssues')) return send(res,200,{data:{viewer:{assignedIssues:{nodes:[]}}}});
    if(body.query.includes('viewer')) return send(res,200,{data:{viewer:{id:'fixture-user',name:'Fixture Linear',email:'fixture@example.invalid'}}});
  }
  if(PROVIDER==='todoist') {
    if(route==='GET /api/v1/user') return send(res,200,{id:'fixture-user',full_name:'Fixture Todoist',email:'fixture@example.invalid'});
    if(route==='GET /api/v1/tasks') return send(res,200,{results:[],next_cursor:null});
  }
  if(PROVIDER==='supabase' && route==='GET /rest/v1/items') return send(res,200,[{id:1,title:'Fixture row'}]);
  return send(res,501,{error:'Endpoint not modeled',provider:PROVIDER,route});
}).listen(process.env.PORT || 4500, '127.0.0.1');
