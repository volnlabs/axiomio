proc say {m} { exec date >@ stdout; puts "=== $m"; flush stdout }
# record of the local trial; see docs/layout.md
define_corners slow typ fast
foreach {c f} {slow slow_1p08V_125C typ typ_1p20V_25C fast fast_1p32V_m40C} { read_liberty -corner $c pdk/sg13cmos5l_stdcell_$f.lib }
read_lef pdk/sg13cmos5l_tech.lef
read_lef pdk/sg13cmos5l_stdcell.lef
read_verilog netlist.v
link_design tt_um_volnlabs_axiomio
create_clock -name clk -period $period [get_ports clk]
set_clock_uncertainty 0.25 [get_clocks clk]
set_input_delay [expr 0.2*$period] -clock clk [all_inputs -no_clocks]
set_output_delay [expr 0.2*$period] -clock clk [all_outputs]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin X [all_inputs]
set_load 0.006 [all_outputs]
set_timing_derate -early 0.95; set_timing_derate -late 1.05
set_max_fanout 10 [current_design]
set_dont_use {*sighold* *slgcp* *lgcp* *dlh* *ebufn* *einv* }
