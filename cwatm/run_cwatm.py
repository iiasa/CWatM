
#!/usr/bin/env python3.8

"""
::

 -------------------------------------------------
 ######## ##          ##  ####  ######  ##    ##
 ##       ##          ## ##  ##   ##   ####  ####
 ##        ##        ##  ##  ##   ##   ## #### ##
 ##        ##   ##   ## ########  ##  ##   ##   ##
 ##         ## #### ##  ##    ##  ##  ##        ##
 ##         ####  #### ##      ## ## ##          ##
 ##########  ##    ##  ##      ## ## ##          ##

 Community WATer Model


CWATM is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
any later version.

CWATM is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details
<http://www.gnu.org/licenses/>.

# --------------------------------------------------
"""

import time
# wall-clock time at the very beginning of CWatM (before the heavy imports), used to print the total runtime
runstart = time.time()

from cwatm import __author__, __version__, __date__, __copyright__, __maintainer__, __status__

# to work with some versions of Linux  - a workaround with pyexpat is needed
from pyexpat import *
import traceback

import os
import numpy as np
# to work with some versions of Linux  - a workaround with pyexpat is needed
import glob
import sys
import datetime


import numpy
import pandas
import netCDF4

from cwatm.management_modules.configuration import globalFlags, settingsfile, versioning, platform1, parse_configuration, read_metanetcdf, dateVar, CWATMRunInfo, outputDir, timeMesSum, timeMesString, globalclear, calibclear
from cwatm.management_modules.data_handling import Flags, cbinding
from cwatm.management_modules.caching import closefiles
from cwatm.management_modules.timestep import checkifDate
from cwatm.management_modules.dynamicModel import ModelFrame
from cwatm.management_modules.checks import save_check
from cwatm.cwatm_model import CWATModel
from cwatm.management_modules.globals import *
from cwatm.management_modules.messages import CWATMError, print_cwatm_error
from cwatm.version import *

# number of the CWatM error that stopped the last run of main() or mainwarm(), 0 if none (checked by pytest)
errornumber = 0

if "modflow_coupling" in option:
    if checkOption('modflow_coupling'):
        import flopy
        import xmipy

# ---------------------------


def usage():
    """
    Prints some lines describing how to use this program which arguments and parameters it accepts, etc

    * -q --quiet       output progression given as .
    * -v --veryquiet   no output progression is given
    * -l --loud        output progression given as time step, date and discharge
    * -c --check       input maps and stack maps are checked, output for each input map BUT no model run
    * -t --printtime   the computation time for hydrological modules are printed
    * -e --error       error messages with the code lines where the error occurred

    """
    #print('CWatM - Community Water Model')
    #print('Authors: ', __author__)
    #print('Version: ', __version__)
    #print('Date: ', __date__)
    #print('Status: ', __status__)
    print("""
    Arguments list:
    settings.ini     settings file

    -q --quiet       output progression given as .
    -v --veryquiet   no output progression is given
    -l --loud        output progression given as time step, date and discharge
    -c --check       input maps and stack maps are checked, output for each input map BUT no model run
    -t --printtime   the computation time for hydrological modules are printed
    -w --warranty    copyright and warranty information
    -e --error       error messages with the code lines where the error occurred
    """)
    return True


# ==================================================

@closefiles
def CWATMexe(settings):
    """
    Base subroutine of the CWATM model

    * parses the settings file
    * read the information for the netcdf files
    * check if dates are alright
    * check flags for screen output
    * runs the model


    """
    parse_configuration(settings)
    # print option
    # print binding
    # read all the possible option for modelling and for generating output
    # read the settings file with all information about the catchments(s)
    # read the meta data information for netcdf outputfiles
    read_metanetcdf('metaNetcdf.xml')

    # os.chdir(outputDir[0])
    # this prevent from using relative path in settings!

    checkifDate('StepStart', 'StepEnd', 'SpinUp', cbinding('PrecipitationMaps'))
    # checks if end date is later than start date and puts both in dateVar (intStart, intEnd)
    if Flags['check']:
        # -c runs only one day: the dates for the output have to fit (else WaterBalance / WaterCycle output stops)
        dateVar["intEnd"] = dateVar["intStart"]
        dateVar["intSpin"] = dateVar["intStart"]
        dateVar["diffdays"] = 1
        dateVar["dateStart"] = dateVar["dateBegin"]
        versioning['check'] = ""
        versioning['loadinput'] = True
        versioning['refvalue'] = False

    CWATM = CWATModel()
    stCWATM = ModelFrame(CWATM, firstTimestep=dateVar["intStart"], lastTimeStep=dateVar["intEnd"])

    """
    ----------------------------------------------
    Deterministic run
    ----------------------------------------------
    """
    if not(Flags['veryquiet']):
        print(CWATMRunInfo([settingsfile[0], outputDir[0]]))
    if Flags['loud']:
        print("%-6s %10s %11s\n" % ("Step", "Date", "Discharge"), end=' ')

    # all files are closed by closefiles, also after an error
    stCWATM.run()

    # cProfile.run('stLisflood.run()')
    # python -m cProfile -o  l1.pstats cwatm.py settings1.ini
    # gprof2dot -f pstats l1.pstats | dot -T png -o callgraph.png
    # pyreverse -AS -f ALL -o png cwatm.py -p Main

    if Flags['printtime']:
        print("\n\nTime profiling")
        print("%2s %-17s %10s %8s" % ("No", "Name", "time[s]", "%"))

        timeSum = np.array(timeMesSum)
        timePrint = timeSum
        for i in range(len(timePrint)):
            print("%2i %-17s %10.2f %8.1f" % (i, timeMesString[i], timePrint[i], 100 * timePrint[i] / timePrint[-1]))

    if Flags['loud']:
        runtime = int(round(time.time() - runstart))
        print("\nRuntime: %02i:%02i:%02i" % (runtime // 3600, (runtime % 3600) // 60, runtime % 60))

    # return with last value and true for successfull run for pytest
    if Flags['calib']:
        return (CWATM.var.meteo,True, CWATM.var.firstout)
    else:
        return(True, CWATM.var.firstout)

@closefiles
def CWATMexe2(settings,meteo):
    """
    Base subroutine of the CWATM model for calibration

    * parses the settings file
    * read the information for the netcdf files
    * check if dates are alright
    * check flags for screen output
    * loads meteo data from MEMORY
    * runs the model


    """
    parse_configuration(settings)
    read_metanetcdf('metaNetcdf.xml')

    checkifDate('StepStart', 'StepEnd', 'SpinUp', cbinding('PrecipitationMaps'))
    # checks if end date is later than start date and puts both in dateVar (intStart, intEnd)

    days = 1 + dateVar["intEnd"] - dateVar["intStart"]
    for i in inputcounter.keys():
        inputcounter[i] = inputcounter[i] - days


    CWATM = CWATModel()
    # if GUI calls to check the maskmap
    if Flags['maskmap']:  return
    CWATM.var.meteo = meteo

    stCWATM = ModelFrame(CWATM, firstTimestep=dateVar["intStart"], lastTimeStep=dateVar["intEnd"])

    if Flags['loud']:
        print("%-6s %10s %11s\n" % ("Step", "Date", "Discharge"), end=' ')

    # all files are closed by closefiles, also after an error
    stCWATM.run()

    if Flags['printtime']:
        print("\n\nTime profiling")
        print("%2s %-17s %10s %8s" % ("No", "Name", "time[s]", "%"))

        timeSum = np.array(timeMesSum)
        timePrint = timeSum
        for i in range(len(timePrint)):
            print("%2i %-17s %10.2f %8.1f" % (i, timeMesString[i], timePrint[i], 100 * timePrint[i] / timePrint[-1]))


    # return with last value and true for successfull run for pytest
    return(True, CWATM.var.firstout)





# ==================================================
# ============== USAGE ==============================
# ==================================================


def GNU():
    """
    prints GNU General Public License information

    """

    print('CWatM - Community Water Model')
    print('Authors: ', __author__)
    print('Version: ', __version__)
    print('Date: ', __date__)
    print()
    print("""
    CWATM is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details
    <http://www.gnu.org/licenses/>.
    """)
    sys.exit(1)


def headerinfo(usage=0):
    """
    Print the information on top of each run
    
    this is collecting the last change of one of the source files
    in order to give more information of the settingsfile and the version of cwatm
    this information is put in the result files .tss and .nc
    """
    versioning['git'] = get_version_info()
    versioning['exe'] = __file__
    versioning['lastdate'] = versioning['git']['commit_date'][0:10]
    __date__ = versioning['lastdate']
    versioning['lastfile'] = "___"
    # versioning all input files
    versioning['input'] = ""
    # also the dates: a file which is already in this list is not written into versioning['input'] again
    versioning['inputdates'] = {}
    versioning['version'] = __version__
    versioning['platform'] = platform1

    s = "CWATM - Community Water Model Version: " + versioning['git']['label'] + ", Date: " + versioning['lastdate'] + "\n"
    s += "International Institute of Applied Systems Analysis (IIASA)\n"
    s += "Running under platform: " + platform1 + "\n"
    s += "-----------------------------------------------------------"


    if usage == 1:
        if versioning['git']['dirty'] is False:
            s += "\nNo change to last git commit\n"
        elif versioning['git']['dirty'] is None:
            s += "\nGit cannot be checked\n"
        else:
            s += "\nChanged files to last git commit:\n"
            for pyf in versioning['git']['changed']:
                s += pyf + "\n"


    if not (Flags['veryquiet']) and not (Flags['quiet']):
        print (s)

    return s

def mainwarm(settings, args, meteo):
    success = False
    global errornumber, runstart
    errornumber = 0
    #print ("Warm start CWatM")

    calibclear()
    if ("pytest" in sys.modules) or ("PySide6" in sys.modules):
        globalclear()
        runstart = time.time()

    globalFlags(settings, args, settingsfile, Flags)
    Flags['warm'] = True

    s = headerinfo()

    if Flags['gui']:
        Flags['warm'] = False
        if Flags['maskmap']:
            CWATMexe2(settingsfile[0], meteo)
            return dateVar['maskmap']
        else:
            try:
                success, last_dis = CWATMexe2(settingsfile[0], meteo)
                return success, last_dis
            except Exception as e:
                # return in a controlled way with success = False
                if isinstance(e, CWATMError):
                    errornumber = e.errornumber
                    print_cwatm_error(e, Flags['error'])
                else:
                    traceback.print_exc()
                return False, 0

    
    if isinstance(meteo, np.ndarray):
        success, last_dis = CWATMexe2(settingsfile[0],meteo)
    else:
        Flags['warm'] = False
        success, last_dis = CWATMexe(settingsfile[0])
    return success, last_dis



def main(settings, args):
    success = False
    global errornumber, runstart
    errornumber = 0
    # Check if excution comes from pytest or from GUi -> delete all info from previous runs
    if ("pytest" in sys.modules) or ("PySide6" in sys.modules):
        globalclear()
        runstart = time.time()

    globalFlags(settings, args, settingsfile, Flags)
    if Flags['use']:
        usage()
    if Flags['warranty']:
        GNU()
    # setting of global flag e.g checking input maps, producing more output information
    headerinfo()

    if Flags['calib']:
        try:
            meteo,success, last_dis = CWATMexe(settingsfile[0])
        finally:
            # also after an error: the next run in the same Python process (e.g. pytest) is a normal run again
            Flags['calib'] = False
        return meteo,success, last_dis
    else:
        try:
            if Flags['check']:
                Flags['warm'] = False
                versioning['checkargs'] = args
                success, last_dis = CWATMexe(settingsfile[0])
                save_check()
                last_dis = versioning['check']
                versioning.clear()
                return success, last_dis

            else:
                success, last_dis = CWATMexe(settingsfile[0])
                return success, last_dis
        except Exception as e:
            # return in a controlled way with success = False
            if isinstance(e, CWATMError):
                errornumber = e.errornumber
                print_cwatm_error(e, Flags['error'])
            else:
                traceback.print_exc()
            return False, 0
        finally:
            # also after an error: otherwise the next run in the same Python process (e.g. pytest) is a check run of one day
            Flags['check'] = False


def parse_args():
    if len(sys.argv) < 2:
        headerinfo(1)
        usage()
        sys.exit(0)
    else:
        return sys.argv[1],sys.argv[2:]


def run_from_command_line():
    """
    Run CWatM from the command line and end the process with exit code 0 (run successful) or 1 (the run
    stopped with an error), so scripts and Slurm jobs can see if a run failed.
    The CWatM error number is printed and stored in errornumber (exit codes only go up to 255).
    """
    settings, args = parse_args()
    result = main(settings, args)
    # main returns (success, last_dis) or with option calib (meteo, success, last_dis)
    success = result[-2]
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    run_from_command_line()
