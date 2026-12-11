#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Regenerate rigorous examples and validate printed native MP results.

Run after native/RV32 MP validation to attach those results' rounding proofs:
    python3 tools/certify_examples.py --require-mp
"""
from fractions import Fraction
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import sys
import unittest
import highprec as h

ROOT=Path(__file__).resolve().parents[1]

CASES=[
 ('gaussian_finite','exp(-x*x)',0,1,{},100),
 ('fresnel','sin(x*x)',0,2,{},100),
 ('sine_integral','sin(x)/x',0,10,{},100),
 ('log_integral_2_10','1/log(x)',2,10,{},100),
 ('log_endpoint','log(x)',0,1,{},100),
 ('inverse_sqrt','1/sqrt(x)',0,1,{},100),
 ('interior_inverse_sqrt','1/sqrt(abs(x))',-1,1,{},100),
 ('weighted_log_endpoint','exp(x)*log(x)',0,1,{},100),
 ('exponential_tail','exp(-x)',0,'inf',{},100),
 ('gaussian_whole_line','exp(-x*x)','-inf','inf',{},100),
 ('cauchy_whole_line','1/(1+x*x)','-inf','inf',{},100),
 ('pv_symmetric','1/x',-1,1,{'pv':['0']},100),
 ('pv_asymmetric','1/x',-1,2,{'pv':['0']},100),
 ('pv_shifted','x/(x-1)',0,2,{'pv':['1']},100),
 ('pv_multiple','1/(x*x-1)',-2,2,{'pv':['-1','1']},100),
 ('pv_exp','exp(x)/x',-1,1,{'pv':['0']},100),
 ('pv_general_remainder','sin(x)/(x-1)',0,2,{'pv':['1']},100),
 ('pv_odd_third_order','1/x^3',-1,2,{'pv':['0']},100),
 ('pv_mixed_odd_orders','1/x^3+1/x',-1,2,{'pv':['0']},100),
 ('pv_infinity','x/(1+x*x)','-inf','inf',{'pv_infinity':True},100),
 ('li_standard_pv','1/log(x)',0,2,{'pv':['1']},100),
 ('cancellation','(exp(1e-100*x)-1)/1e-100',0,1,{},100),
]


def certify_native(path,roots,integrals,required=False):
    if not path.exists():
        if required:raise RuntimeError('native MP report is required: '+str(path))
        return {'performed':False,'reason':'native MP report not present'}
    payload=path.read_bytes();data=json.loads(payload)
    refs={'li_root':next(r for r in roots if r['case']=='li_root_512_digits'),
          'gaussian_integral':next(r for r in integrals if r['case']=='gaussian_512_digits')}
    checks=[]
    for record in data['records']:
        for platform_name in ('host','rv32'):
            if platform_name not in record:continue
            for field,ref in refs.items():
                text=record[platform_name][field]
                number=Fraction(text)
                # Native MP reports use fixed-point decimal output, no exponent.
                places=len(text.split('.')[1]) if '.' in text else 0
                half_ulp=Fraction(1,2*10**places)
                lo,hi=Fraction(ref['exact_lower_bound']),Fraction(ref['exact_upper_bound'])
                passed=number-half_ulp<lo and hi<number+half_ulp
                checks.append({'precision_bits':record['precision_bits'],'platform':platform_name,
                    'field':field,'printed_value':text,'printed_decimal_places':places,
                    'printed_significant_digits':record.get('printed_significant_digits'),
                    'correct_rounding_of_entire_printed_string':passed,
                    'certified_absolute_error_bound':h.ratstr(max(abs(number-lo),abs(number-hi))),
                    'reference_certificate':ref['case']})
                if not passed:raise RuntimeError(f'native MP string failed rounding certificate: {record["precision_bits"]}/{platform_name}/{field}')
    if not any(c['precision_bits']==512 for c in checks):raise RuntimeError('MP512 validation record missing')
    return {'performed':True,'passed':True,'source':str(path),'source_sha256':hashlib.sha256(payload).hexdigest(),
            'scope':'Correct rounding of every printed decimal string, using enclosing Arb certificates. 512 MP bits are not 512 decimal digits.',
            'checks':checks}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'results/highprec.json')
    p.add_argument('--mp-results',type=Path,default=ROOT/'results/mp_validation.json')
    p.add_argument('--require-mp',action='store_true')
    args=p.parse_args(argv)
    suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern='test_highprec.py')
    tests=unittest.TextTestRunner(verbosity=1).run(suite)
    if not tests.wasSuccessful():return 1
    out={'schema':'xcal.highprec.certificates.v2','description':'Actual rigorous ball-arithmetic software certificates; no hardware acceleration claim.',
         'versions':{n:importlib.metadata.version(n) for n in ('python-flint','sympy','mpmath')},
         'flint':h.flint.__FLINT_VERSION__,'python':platform.python_version(),
         'tests':{'groups':tests.testsRun,'status':'all_passed','generator':'python3 tools/certify_examples.py --require-mp'},
         'integrals':[],'roots':[],'rejections':[]}
    for name,expr,a,b,options,d in CASES:
        report=h.integrate(expr,a,b,d,**options).report
        out['integrals'].append({'case':name,**report})
    for d in (50,200,512):
        out['integrals'].append({'case':f'gaussian_{d}_digits',**h.integrate('exp(-x*x)',0,1,d).report})
    for d in (100,200,512):
        out['roots'].append({'case':f'li_root_{d}_digits',**h.root('li(x)','1.1','2',d).report})
    out['roots'].append({'case':'generic_integral_defined_root',**h.root(h.IntegralFunction('exp(-x*x)',0,'1/2'),0,1,100).report})
    out['roots'].append({'case':'root_at_symbolic_midpoint',**h.root('cos(x)',0,'pi',100).report})
    rejections=[
        ('ordinary_1_over_x_endpoint',lambda:h.integrate('1/x',0,1,50)),
        ('ordinary_1_over_x_interior',lambda:h.integrate('1/x',-1,1,50)),
        ('even_order_pv',lambda:h.integrate('1/x^2',-1,1,50,pv=['0'])),
        ('mixed_even_laurent_pv',lambda:h.integrate('exp(x)/x^3',-1,1,50,pv=['0'])),
        ('ordinary_odd_divergent_whole_line',lambda:h.integrate('x/(1+x*x)','-inf','inf',50)),
        ('false_root_across_pole',lambda:h.root('1/x',-1,1,50)),
        ('false_root_derivative_erased_jump',lambda:h.root('atan(tan(x))',1,2,20)),
        ('false_root_shifted_erased_jump',lambda:h.root('atan(tan(x))+1/10',1,2,20)),
        ('raw_undefined_removable_root',lambda:h.root('(x*x-1)/(x-1)-2',0,2,20)),
        ('sqrt2_outside_requested_bracket',lambda:h.root('x*x-2','sqrt(2)+1e-100',2,20)),
        ('pi_outside_requested_bracket',lambda:h.root('x-pi','pi+1e-100',4,20)),
        ('sin_root_outside_requested_bracket',lambda:h.root('sin(x)','pi+1e-100',4,20)),
        ('empty_uncertain_endpoint_bracket',lambda:h.root('0','sqrt(2)+1e-100','sqrt(2)',20)),
        ('erased_log_domain_in_integral',lambda:h.integrate('exp(log(x))',-2,-1,30)),
        ('cancelled_invalid_log_constants',lambda:h.integrate('log(-1)-log(-1)',0,1,30)),
        ('cancelled_invalid_log_variables',lambda:h.integrate('log(x)-log(x)',-2,-1,30)),
        ('squared_invalid_real_sqrt',lambda:h.integrate('sqrt(x)^2',-2,-1,30)),
        ('cancelled_invalid_log_quotient',lambda:h.integrate('log(x)/log(x)',-2,-1,30)),
        ('zero_times_undefined_real_function',lambda:h.integrate('0*log(x)',-2,-1,30)),
        ('domain_violation_between_sample_points',lambda:h.integrate('0*log((x-1/5)*(x-2/5))',0,1,30)),
        ('erased_domain_in_infinite_transform',lambda:h.integrate('log(-1)-log(-1)+exp(-x)',0,'inf',30)),
        ('erased_domain_in_pv_transform',lambda:h.integrate('log(x)-log(x)+1/x',-1,1,30,pv=['0'])),
        ('erased_domain_in_integral_defined_root',lambda:h.root('exp(log(x))',-2,-1,30,integral_a=-2,target=-1)),
        ('invalid_real_endpoint_expression',lambda:h.integrate('x','exp(log(-1))',0,30)),
        ('invalid_integral_function_target',lambda:h.IntegralFunction('x',0,'sqrt(-1)^2',digits=30)(1)),

    ]
    for name,fn in rejections:
        try:fn()
        except h.CalculusError as exc:
            out['rejections'].append({'case':name,'status':'not_certified','error_type':type(exc).__name__,'reason':str(exc)})
        else:raise RuntimeError('expected rejection did not occur: '+name)
    out['native_mp_string_certificates']=certify_native(args.mp_results,out['roots'],out['integrals'],args.require_mp)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps({'output':str(args.output),'tests':tests.testsRun,'integrals':len(out['integrals']),
       'roots':len(out['roots']),'rejections':len(out['rejections']),'native_mp_strings':len(out['native_mp_string_certificates'].get('checks',[])),
       'passed':True},indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
