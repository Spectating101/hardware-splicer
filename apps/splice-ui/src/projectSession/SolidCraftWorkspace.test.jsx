import {render,screen,fireEvent,waitFor} from "@testing-library/react";
import {afterEach,expect,it,vi} from "vitest";
import SolidCraftWorkspace,{exactPart} from "./SolidCraftWorkspace.jsx";
const part={node_name:"pen_clamp",part_id:"pen-clamp"};
const selection={items:[{type:"body",name:"pen_clamp"}]};
afterEach(()=>vi.unstubAllGlobals());
it("maps only an exact unique body and unique retained scene id",()=>{
  expect(exactPart(selection,[part])).toEqual(part);
  expect(exactPart(selection,[part,{...part,part_id:"another"}])).toBeNull();
  expect(exactPart(selection,[part,{...part,node_name:"another"}])).toBeNull();
  expect(exactPart({items:[{type:"face",name:"pen_clamp"}]},[part])).toBeNull();
  expect(exactPart({items:[{type:"body",name:"Pen_clamp"}]},[part])).toBeNull();
  expect(exactPart({items:[...selection.items,...selection.items]},[part])).toBeNull();
});
it("keeps the existing viewer available if optional CAD is absent",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:false}));
  const exit=vi.fn();
  render(<SolidCraftWorkspace sceneId="plotter" revision="v1" onExit={exit}/>);
  expect(await screen.findByRole("alert")).toHaveTextContent("unavailable");
  fireEvent.click(screen.getByRole("button",{name:"Return to HS viewer"}));
  expect(exit).toHaveBeenCalledTimes(1);
  expect(screen.queryByTitle("SolidCraft reference editor")).toBeNull();
});
it("shows a concise local-operator provisioning hint on 404 without breaking HS viewer fallback",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:false,status:404}));
  const exit=vi.fn();
  render(<SolidCraftWorkspace sceneId="ender3-penplotter-digital" revision="v1" onExit={exit}/>);
  const alert=await screen.findByRole("alert");
  expect(alert).toHaveTextContent("unavailable");
  expect(alert).toHaveTextContent("hs-tools install SolidCraft");
  expect(alert).toHaveTextContent("HARDWARE_SPLICER_SOLIDCRAFT_ROOT");
  fireEvent.click(screen.getByRole("button",{name:"Return to HS viewer"}));
  expect(exit).toHaveBeenCalledTimes(1);
  expect(screen.queryByTitle("SolidCraft reference editor")).toBeNull();
});
it("maps an unedited scratch document but refuses a changed one",async()=>{
  const data={scene_id:"plotter",revision:"v1",version:"0.67.1",document:"{}",parts:[part]};
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>data}));
  const select=vi.fn();let text="original";
  render(<SolidCraftWorkspace sceneId="plotter" revision="v1" onSceneSelection={select}/>);
  const iframe=await screen.findByTitle("SolidCraft reference editor");
  iframe.contentWindow.solidcraft={request:vi.fn(async method=>method==="document.export"?{text}:{}),
    execute:vi.fn(async()=>selection)};
  const button=await screen.findByRole("button",{name:"Use selected reference part"});
  fireEvent.click(button);
  await waitFor(()=>expect(select).toHaveBeenCalledWith({sceneId:"plotter",revision:"v1",key:"v1:part:pen-clamp",part}));
  select.mockClear();text="changed";
  fireEvent.click(button);
  expect(await screen.findByText(/Scratch document changed/)).toBeVisible();
  expect(select.mock.calls).toEqual([[null]]);
});
