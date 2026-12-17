import {act,render,screen,fireEvent} from "@testing-library/react";
import {describe,it,expect,vi} from "vitest";
import SubstitutionStudy, {readSubstitutionHandoff} from "./SubstitutionStudy.jsx";
import {assessPartSubstitution,fetchPartSubstitution,listPartSubstitutions,proposePartSubstitution,searchSubstitutionModules} from "./digitalStudyApi";
vi.mock("./digitalStudyApi",()=>({assessPartSubstitution:vi.fn(),fetchPartSubstitution:vi.fn(),listPartSubstitutions:vi.fn(),proposePartSubstitution:vi.fn(),searchSubstitutionModules:vi.fn(),substitutionBundleUrl:() => "/bundle"}));
describe("substitution study",()=>{
 it("uses the retained assembly and exact selected identity; displays unknowns and nominal comparison without writing a project",async()=>{
  const assembly={parts:[{part_id:"motor",name:"Old motor",dimensions_mm:[40,40,20]}],connections:[],enclosure:null,scenarios:[]};
  const candidate={part_id:"donor",name:"Donor motor"};
  assessPartSubstitution.mockResolvedValue({assessment:{assessment_id:"a",source_revision:4,baseline_binding:"retained_part_assembly",report:{status:"unresolved",replacement:{original_profile:assembly.parts[0],candidate_profile:candidate},checks:[{status:"unknown",domain:"mechanical",message:"Missing dimensions"}]},geometry:{status:"not_requested"}}});
  render(<SubstitutionStudy projectId="p" revision={4} assembly={assembly} selectedId="motor"/>);
  fireEvent.click(screen.getByText("Prepare substitution"));
  fireEvent.change(screen.getByLabelText("Candidate profile JSON"),{target:{value:JSON.stringify(candidate)}});
  fireEvent.click(screen.getByText("Assess substitution"));
  expect(await screen.findByText("Declared checks · unresolved")).toBeInTheDocument();
  expect(screen.getByText("Dimensions unknown")).toBeInTheDocument();
  expect(screen.getByText("Missing dimensions")).toBeInTheDocument();
  expect(assessPartSubstitution).toHaveBeenCalledWith("p",4,{...assembly,replace_part_id:"motor",candidate},false,expect.any(AbortSignal));
 });
});

describe("saved studies and review handoff",()=>{
 const assembly={parts:[{part_id:"motor",name:"Original motor",dimensions_mm:[40,40,20]}],connections:[],enclosure:null,scenarios:[]};
 const assessment={assessment_id:"saved-a",source_revision:4,report:{status:"requires_adaptation",replacement:{original_profile:assembly.parts[0],candidate_profile:{part_id:"new",name:"Candidate",dimensions_mm:[50,40,20]}}},geometry:{status:"not_requested"}};
 it("reopens a retained study and submits only a pending engineering review",async()=>{
   listPartSubstitutions.mockResolvedValue({assessments:[{assessment_id:"saved-a",source_revision:4,candidate_name:"Candidate",status:"requires_adaptation",current_for_project:true}]});
   fetchPartSubstitution.mockResolvedValue({assessment,current_for_project:true,evaluator_matches_current:true});
   proposePartSubstitution.mockResolvedValue({review:{review_id:"r1",status:"pending"}});
   render(<SubstitutionStudy projectId="p" revision={4} assembly={assembly}/>);
   fireEvent.click(screen.getByRole("button",{name:"Saved studies"}));
   fireEvent.click(await screen.findByRole("button",{name:/Candidate · r4/}));
   const submit=await screen.findByRole("button",{name:"Submit for engineering review"});
   fireEvent.click(submit);
   expect(await screen.findByText(/Review r1 · pending/)).toBeInTheDocument();
   expect(proposePartSubstitution).toHaveBeenCalledWith("p","saved-a",4,expect.any(AbortSignal));
   expect(screen.queryByRole("button",{name:"Submit for engineering review"})).toBeNull();
 });
 it("does not propose from a historical assessment",async()=>{
   listPartSubstitutions.mockResolvedValue({assessments:[{assessment_id:"saved-a",source_revision:4,candidate_name:"Candidate",status:"requires_adaptation",current_for_project:false}]});
   fetchPartSubstitution.mockResolvedValue({assessment,current_for_project:false,evaluator_matches_current:true});
   render(<SubstitutionStudy projectId="p" revision={5} assembly={assembly}/>);
   fireEvent.click(screen.getByRole("button",{name:"Saved studies"}));
   fireEvent.click(await screen.findByRole("button",{name:/Candidate · r4/}));
   expect(await screen.findByText(/Historical assessment/)).toBeInTheDocument();
   expect(screen.queryByRole("button",{name:"Submit for engineering review"})).toBeNull();
 });
 it("module selection drafts identity only and does not run assessment",async()=>{
   assessPartSubstitution.mockClear();
   searchSubstitutionModules.mockResolvedValue({modules:[{id:"esp32",label:"ESP32 module"}]});
   render(<SubstitutionStudy projectId="p" revision={4} assembly={assembly}/>);
   fireEvent.click(screen.getByRole("button",{name:"Prepare substitution"}));
   fireEvent.change(screen.getByLabelText("Search module catalogue"),{target:{value:"esp32"}});
   fireEvent.click(screen.getByRole("button",{name:"Search modules"}));
   fireEvent.change(await screen.findByLabelText("Module identity"),{target:{value:"esp32"}});
   expect(JSON.parse(screen.getByLabelText("Candidate profile JSON").value)).toEqual({part_id:"catalogue:esp32",name:"ESP32 module"});
   expect(assessPartSubstitution).not.toHaveBeenCalled();
 });
});

describe("agent handoff",()=>{
  const spec={parts:[{part_id:"motor",name:"Original"}],connections:[],replace_part_id:"motor",candidate:{part_id:"new",name:"Candidate"}};
  const handoff={schema:"hardware_splicer.substitution_handoff.v1",specification:spec};
  it("imports the exact declaration from retained agent results, not a verdict",()=>{
    const entry={result:{ok:true,result:{handoff,report:{physical_authority_granted:true}}}};
    expect(readSubstitutionHandoff(JSON.stringify([entry,{result:{ok:false}}]))).toEqual(spec);
    expect(readSubstitutionHandoff(JSON.stringify(handoff))).toEqual(spec);
    expect(()=>readSubstitutionHandoff(JSON.stringify([entry,entry]))).toThrow(/More than one/);
    expect(()=>readSubstitutionHandoff(JSON.stringify({report:{ok:true}}))).toThrow(/Expected/);
  });
  it("requires explicit reassessment of an imported agent handoff",async()=>{
    assessPartSubstitution.mockClear();
    assessPartSubstitution.mockResolvedValue({assessment:{assessment_id:"a",source_revision:4,report:{status:"unresolved"}}});
    render(<SubstitutionStudy projectId="p" revision={4} assembly={{parts:spec.parts,connections:[]}}/>);
    fireEvent.click(screen.getByRole("button",{name:"Prepare substitution"}));
    const file=new File([JSON.stringify(handoff)],"handoff.json",{type:"application/json"});
    file.text=async()=>JSON.stringify(handoff);
    fireEvent.change(screen.getByLabelText("Import agent substitution handoff"),{target:{files:[file]}});
    expect(await screen.findByText(/Agent handoff imported/)).toBeInTheDocument();
    expect(assessPartSubstitution).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button",{name:"Assess substitution"}));
    expect(await screen.findByText(/Declared checks · unresolved/)).toBeInTheDocument();
    expect(assessPartSubstitution).toHaveBeenCalledWith("p",4,spec,false,expect.any(AbortSignal));
  });
});

it("opens an exact requested part and never silently replaces an existing draft",async()=>{
  const assembly={parts:[{part_id:"first",name:"First"},{part_id:"second",name:"Second"}],connections:[]};
  assessPartSubstitution.mockClear();
  const {rerender}=render(<SubstitutionStudy projectId="p" revision={4} assembly={assembly} prepareRequest={{partId:"second"}}/>);
  expect(await screen.findByLabelText("Replace assembly part")).toHaveValue("second");
  fireEvent.change(screen.getByLabelText("Candidate profile JSON"),{target:{value:'{"part_id":"draft"}'}});
  rerender(<SubstitutionStudy projectId="p" revision={4} assembly={assembly} prepareRequest={{partId:"first"}}/>);
  expect(await screen.findByText(/Existing study is unchanged/)).toBeInTheDocument();
  expect(screen.getByLabelText("Replace assembly part")).toHaveValue("second");
  expect(screen.getByLabelText("Candidate profile JSON")).toHaveValue('{"part_id":"draft"}');
  fireEvent.click(screen.getByRole("button",{name:"Start new study for selected part"}));
  expect(screen.getByLabelText("Replace assembly part")).toHaveValue("first");
  expect(screen.getByLabelText("Candidate profile JSON")).toHaveValue("");
  expect(assessPartSubstitution).not.toHaveBeenCalled();
});

it.each([true,false])("falls back to a unique retained part when available (%s)",(hasUnique)=>{
  const parts=[{part_id:"duplicate",name:"First"},{part_id:"duplicate",name:"Second"}];
  if(hasUnique)parts.push({part_id:"unique",name:"Unique"});
  assessPartSubstitution.mockClear();
  render(<SubstitutionStudy projectId="p" revision={4} assembly={{parts,connections:[]}} selectedId="duplicate"/>);
  fireEvent.click(screen.getByRole("button",{name:"Prepare substitution"}));
  expect(screen.getByLabelText("Replace assembly part")).toHaveValue(hasUnique?"unique":"");
  expect(screen.queryByRole("option",{name:/duplicate/})).toBeNull();
  fireEvent.change(screen.getByLabelText("Candidate profile JSON"),{target:{value:'{"part_id":"new"}'}});
  expect(screen.getByRole("button",{name:"Assess substitution"}).disabled).toBe(!hasUnique);
  expect(assessPartSubstitution).not.toHaveBeenCalled();
});

it.each(["assess","reopen"])("ignores a delayed handoff import after %s starts",async(operation)=>{
  const assembly={parts:[{part_id:"motor",name:"Original"}],connections:[]};
  const spec={...assembly,replace_part_id:"motor",candidate:{part_id:"imported",name:"Late import"}};
  let finishImport,finishOperation;
  const file=new File([""],"handoff.json",{type:"application/json"});
  file.text=()=>new Promise(resolve=>{finishImport=resolve;});
  const response={assessment:{assessment_id:"saved",source_revision:4,report:{status:"unresolved"}}};
  const pending=new Promise(resolve=>{finishOperation=resolve;});
  listPartSubstitutions.mockResolvedValue({assessments:[{assessment_id:"saved",candidate_name:"Saved",source_revision:4,status:"unresolved"}]});
  fetchPartSubstitution.mockReturnValueOnce(pending);
  assessPartSubstitution.mockReturnValueOnce(pending);
  render(<SubstitutionStudy projectId="p" revision={4} assembly={assembly}/>);
  fireEvent.click(screen.getByRole("button",{name:operation==="assess"?"Prepare substitution":"Saved studies"}));
  if(operation==="reopen")await screen.findByRole("button",{name:/Saved · r4/});
  const draft='{"part_id":"draft","name":"Draft"}';
  fireEvent.change(screen.getByLabelText("Candidate profile JSON"),{target:{value:draft}});
  fireEvent.change(screen.getByLabelText("Import agent substitution handoff"),{target:{files:[file]}});
  fireEvent.click(screen.getByRole("button",{name:operation==="assess"?"Assess substitution":/Saved · r4/}));
  await act(async()=>finishImport(JSON.stringify({schema:"hardware_splicer.substitution_handoff.v1",specification:spec})));
  expect(screen.queryByText(/Agent handoff imported/)).toBeNull();
  expect(screen.getByLabelText("Candidate profile JSON")).toHaveValue(draft);
  await act(async()=>finishOperation(response));
  expect(screen.getByText("Declared checks · unresolved")).toBeInTheDocument();
  expect(screen.queryByText(/Agent handoff imported/)).toBeNull();
  // Clear unused one-shot implementations before the next parameterized case.
  assessPartSubstitution.mockReset();fetchPartSubstitution.mockReset();
});

it("disables preparing while a saved-study request is still outstanding",async()=>{
  let finishList;
  listPartSubstitutions.mockReturnValueOnce(new Promise(resolve=>{finishList=resolve;}));
  render(<SubstitutionStudy projectId="p" revision={4} assembly={{parts:[{part_id:"motor",name:"Motor"}],connections:[]}}/>);
  fireEvent.click(screen.getByRole("button",{name:"Prepare substitution"}));
  // Two interactions in one batch can close the editor while the request starts.
  const saved=screen.getByRole("button",{name:"Saved studies"});
  const close=screen.getByRole("button",{name:"Close study"});
  act(()=>{fireEvent.click(saved);fireEvent.click(close);});
  expect(screen.getByRole("button",{name:"Prepare substitution"})).toBeDisabled();
  await act(async()=>finishList({assessments:[]}));
  expect(screen.getByRole("button",{name:"Prepare substitution"})).toBeEnabled();
});
