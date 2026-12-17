import {render,screen,fireEvent} from "@testing-library/react";
import {describe,it,expect,vi} from "vitest";
import SubstitutionStudy from "./SubstitutionStudy.jsx";
import {assessPartSubstitution} from "./digitalStudyApi";
vi.mock("./digitalStudyApi",()=>({assessPartSubstitution:vi.fn(),substitutionBundleUrl:() => "/bundle"}));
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
