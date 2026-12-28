pin_access
global_route -guide_file route.guide -congestion_iterations 60 -verbose
say globalrouted
estimate_parasitics -global_routing
report_worst_slack -max
report_worst_slack -min
write_db grt.odb
repair_antennas sg13cmos5l_antennanp/A
detailed_route -output_drc drt.drc -output_maze maze.log -verbose 1 -droute_end_iter 50
say detailrouted
check_antennas
write_db drt.odb
write_def axiomio.def
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file pdk/rcx.rules
write_spef axiomio.spef
read_spef axiomio.spef
say signoff
report_worst_slack -max
report_worst_slack -min
report_tns
report_checks -path_delay max -format full_clock
report_checks -path_delay min -format full_clock
report_check_types -max_slew -max_cap -max_fanout -violators
report_design_area
report_power
report_clock_min_period
write_verilog final.v
say end
